"""Read GameMaker project metadata without modifying project files."""

from __future__ import annotations

import json
import re
import uuid
from io import BytesIO
from pathlib import Path
from typing import Any

from PIL import Image

from .sprites import png_size, sprite_metadata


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


def _write_yy(path: Path, data: dict[str, Any]) -> None:
    """Replace one metadata file only after the new content is fully written."""
    temporary = path.with_suffix(path.suffix + ".tmp")
    try:
        temporary.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def _append_yy_array(path: Path, key: str, item: dict[str, Any], occurrence: int = 0) -> None:
    """Append to a GameMaker array while retaining the file's layout."""
    raw = path.read_bytes()
    bom = b"\xef\xbb\xbf" if raw.startswith(b"\xef\xbb\xbf") else b""
    source = raw[len(bom):].decode("utf-8")
    matches = list(re.finditer(rf'"{re.escape(key)}"\s*:\s*\[', source))
    if occurrence >= len(matches):
        raise ValueError(f"Missing {key} array in {path}")
    opening = matches[occurrence].end() - 1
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
        updated = prefix + insertion + source[line_start:]
    else:
        comma = "" if not body.strip() or body.rstrip().endswith(",") else ","
        updated = source[:closing] + comma + encoded + "," + source[closing:]
    temporary = path.with_suffix(path.suffix + ".tmp")
    try:
        temporary.write_bytes(bom + updated.encode("utf-8"))
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def _resource_name(name: str) -> str:
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", name):
        raise ValueError("Resource names must contain only letters, digits, and underscores")
    return name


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

    def _resource_reference(self, name: str) -> dict[str, str] | None:
        matches = []
        for entry in self._resource_entries():
            reference = entry.get("id", entry)
            if isinstance(reference, dict) and reference.get("name") == name:
                path = reference.get("path")
                if not isinstance(path, str):
                    raise ValueError(f"Resource has no path: {name}")
                self._inside_project(path)
                matches.append({"name": name, "path": path})
        if len(matches) > 1:
            raise ValueError(f"More than one resource is named {name}")
        return matches[0] if matches else None

    def _resource_exists(self, name: str) -> bool:
        return self._resource_reference(name) is not None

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
        resource = self._resource_reference(name)
        if resource is None:
            raise ValueError(f"Resource not found: {name}")
        return {"path": resource["path"], "metadata": read_yy(self._inside_project(resource["path"]))}

    def read_gml(self, relative_path: str) -> str:
        """Read a GML file within the project."""
        path = self._inside_project(relative_path)
        if path.suffix.lower() != ".gml" or not path.is_file():
            raise ValueError(f"Expected an existing .gml file: {relative_path}")
        return path.read_text(encoding="utf-8-sig")

    def replace_gml(self, relative_path: str, old: str, new: str) -> dict[str, str]:
        """Replace one exact GML snippet, preserving its surrounding formatting."""
        path = self._inside_project(relative_path)
        if path.suffix.lower() != ".gml" or not path.is_file():
            raise ValueError(f"Expected an existing .gml file: {relative_path}")
        if not old:
            raise ValueError("Old GML snippet must not be empty")
        raw = path.read_bytes()
        source = raw.decode("utf-8-sig")
        count = source.count(old)
        if count != 1:
            raise ValueError(f"Expected one matching GML snippet; found {count}")
        bom = b"\xef\xbb\xbf" if raw.startswith(b"\xef\xbb\xbf") else b""
        temporary = path.with_suffix(path.suffix + ".tmp")
        try:
            temporary.write_bytes(bom + source.replace(old, new, 1).encode("utf-8"))
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)
        return {"path": relative_path}

    def create_script(self, name: str, code: str) -> dict[str, str]:
        """Create a script resource containing reusable GML functions."""
        name = _resource_name(name)
        if self._resource_exists(name):
            raise ValueError(f"Resource already exists: {name}")
        directory = self.root / "scripts" / name
        if directory.exists():
            raise ValueError(f"Script directory already exists: {directory}")
        metadata = {
            "$GMScript": "v1", "%Name": name, "isCompatibility": False,
            "isDnD": False, "name": name,
            "parent": {"name": "Scripts", "path": "folders/Scripts.yy"},
            "resourceType": "GMScript", "resourceVersion": "2.0",
        }
        relative_path = f"scripts/{name}/{name}.yy"
        directory.mkdir(parents=True)
        _write_yy(directory / f"{name}.yy", metadata)
        (directory / f"{name}.gml").write_text(code, encoding="utf-8")
        _append_yy_array(self.file, "resources", {"id": {"name": name, "path": relative_path}})
        return {"name": name, "path": relative_path}

    def set_script_code(self, name: str, code: str) -> dict[str, str]:
        """Replace the GML source of an existing script resource."""
        script = self._typed_resource(name, "GMScript")
        source = self._inside_project(script["path"]).with_suffix(".gml")
        source.write_text(code, encoding="utf-8")
        return {"name": name, "path": str(source.relative_to(self.root)).replace("\\", "/")}

    def create_object(
        self, name: str, sprite_name: str | None = None,
        create_code: str | None = None, step_code: str | None = None,
        draw_code: str | None = None, draw_gui_code: str | None = None,
    ) -> dict[str, str]:
        """Create an object with optional Create, Step, Draw, and Draw GUI events."""
        name = _resource_name(name)
        if self._resource_exists(name):
            raise ValueError(f"Resource already exists: {name}")
        sprite = None
        if sprite_name is not None:
            sprite = self._resource_reference(sprite_name)
            if (sprite is None or read_yy(self._inside_project(sprite["path"]))
                    .get("resourceType") != "GMSprite"):
                raise ValueError(f"Sprite not found: {sprite_name}")
        path = self.root / "objects" / name
        if path.exists():
            raise ValueError(f"Object directory already exists: {path}")

        event_code = (
            (0, 0, "Create_0.gml", create_code),
            (3, 0, "Step_0.gml", step_code),
            (8, 0, "Draw_0.gml", draw_code),
            (8, 64, "Draw_64.gml", draw_gui_code),
        )
        events = []
        for event_type, event_num, _, code in event_code:
            if code is not None:
                events.append({
                    "$GMEvent": "v1", "%Name": "", "collisionObjectId": None,
                    "eventNum": event_num, "eventType": event_type, "isDnD": False,
                    "name": "", "resourceType": "GMEvent", "resourceVersion": "2.0",
                })
        metadata = {
            "$GMObject": "", "%Name": name, "eventList": events, "managed": True,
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
            "spriteId": None if sprite is None else {"name": sprite_name, "path": sprite["path"]},
            "spriteMaskId": None, "visible": True,
        }
        relative_path = f"objects/{name}/{name}.yy"
        path.mkdir(parents=True)
        _write_yy(path / f"{name}.yy", metadata)
        for _, _, filename, code in event_code:
            if code is not None:
                (path / filename).write_text(code, encoding="utf-8")
        _append_yy_array(self.file, "resources", {"id": {"name": name, "path": relative_path}})
        return {"name": name, "path": relative_path}

    def create_sprite(
        self, name: str, image_paths: list[str], fps: float = 8.0,
        target_width: int | None = None, target_height: int | None = None,
    ) -> dict[str, Any]:
        """Import same-size PNG frames as a centered sprite, optionally resized."""
        name = _resource_name(name)
        if self._resource_exists(name):
            raise ValueError(f"Resource already exists: {name}")
        if not image_paths or len(image_paths) > 32:
            raise ValueError("A sprite needs 1 to 32 PNG frames")
        if not 0 < fps <= 60:
            raise ValueError("Sprite playback speed must be between 0 and 60 FPS")
        sources = [Path(item).expanduser().resolve() for item in image_paths]
        dimensions = [png_size(path) for path in sources]
        if len(set(dimensions)) != 1:
            raise ValueError("All sprite frames must have the same dimensions")
        width, height = dimensions[0]
        if target_width is not None or target_height is not None:
            if (type(target_width) is not int or type(target_height) is not int
                    or not (1 <= target_width <= 4096)
                    or not (1 <= target_height <= 4096)):
                raise ValueError("Target dimensions must be integers from 1 to 4096")
            width, height = target_width, target_height
        directory = self.root / "sprites" / name
        if directory.exists():
            raise ValueError(f"Sprite directory already exists: {directory}")

        frame_ids = [str(uuid.uuid4()) for _ in sources]
        metadata = sprite_metadata(name, width, height, frame_ids, fps)
        layer_id = metadata["layers"][0]["name"]
        directory.mkdir(parents=True)
        for source, frame_id in zip(sources, frame_ids):
            if (target_width, target_height) == (None, None):
                image = source.read_bytes()
            else:
                with Image.open(source) as original:
                    output = BytesIO()
                    original.resize((width, height), Image.Resampling.NEAREST).save(
                        output, format="PNG"
                    )
                    image = output.getvalue()
            (directory / f"{frame_id}.png").write_bytes(image)
            layer_path = directory / "layers" / frame_id
            layer_path.mkdir(parents=True)
            (layer_path / f"{layer_id}.png").write_bytes(image)
        relative_path = f"sprites/{name}/{name}.yy"
        _write_yy(directory / f"{name}.yy", metadata)
        _append_yy_array(self.file, "resources", {"id": {"name": name, "path": relative_path}})
        return {"name": name, "path": relative_path, "width": width,
                "height": height, "frames": len(frame_ids), "origin": "center"}

    def replace_sprite_frames(
        self, name: str, image_paths: list[str], fps: float = 8.0,
    ) -> dict[str, Any]:
        """Replace a sprite's PNG frames without changing its resource name."""
        sprite = self._typed_resource(name, "GMSprite")
        if not image_paths or len(image_paths) > 32:
            raise ValueError("A sprite needs 1 to 32 PNG frames")
        if not 0 < fps <= 60:
            raise ValueError("Sprite playback speed must be between 0 and 60 FPS")
        sources = [Path(item).expanduser().resolve() for item in image_paths]
        dimensions = [png_size(path) for path in sources]
        if len(set(dimensions)) != 1:
            raise ValueError("All sprite frames must have the same dimensions")
        width, height = dimensions[0]
        path = self._inside_project(sprite["path"])
        old = read_yy(path)
        old_frames = [frame["name"] for frame in old.get("frames", [])]
        old_layers = [layer["name"] for layer in old.get("layers", [])]
        if any(not re.fullmatch(r"[0-9a-fA-F-]{36}", value)
               for value in old_frames + old_layers):
            raise ValueError("Sprite contains an invalid frame or layer identifier")
        frame_ids = [str(uuid.uuid4()) for _ in sources]
        metadata = sprite_metadata(name, width, height, frame_ids, fps)
        layer_id = metadata["layers"][0]["name"]

        for source, frame_id in zip(sources, frame_ids):
            image = source.read_bytes()
            (path.parent / f"{frame_id}.png").write_bytes(image)
            layer_path = path.parent / "layers" / frame_id
            layer_path.mkdir(parents=True)
            (layer_path / f"{layer_id}.png").write_bytes(image)
        _write_yy(path, metadata)

        for frame_id in old_frames:
            (path.parent / f"{frame_id}.png").unlink(missing_ok=True)
            layer_path = path.parent / "layers" / frame_id
            for old_layer_id in old_layers:
                (layer_path / f"{old_layer_id}.png").unlink(missing_ok=True)
            if layer_path.is_dir() and not any(layer_path.iterdir()):
                layer_path.rmdir()
        return {"name": name, "path": sprite["path"], "width": width,
                "height": height, "frames": len(frame_ids), "origin": "center"}

    def resize_sprite(self, name: str, width: int, height: int) -> dict[str, Any]:
        """Resize every PNG frame and layer with nearest-neighbor sampling."""
        if (type(width) is not int or type(height) is not int
                or not (1 <= width <= 4096) or not (1 <= height <= 4096)):
            raise ValueError("Sprite dimensions must be integers from 1 to 4096")
        sprite = self._typed_resource(name, "GMSprite")
        path = self._inside_project(sprite["path"])
        data = read_yy(path)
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
        numbers = {
            "width": width, "height": height,
            "seqWidth": float(width), "seqHeight": float(height),
            "xorigin": round(data["sequence"]["xorigin"] * width / old_width),
            "yorigin": round(data["sequence"]["yorigin"] * height / old_height),
            "bbox_left": round(data["bbox_left"] * width / old_width),
            "bbox_right": min(width - 1, round((data["bbox_right"] + 1)
                                        * width / old_width) - 1),
            "bbox_top": round(data["bbox_top"] * height / old_height),
            "bbox_bottom": min(height - 1, round((data["bbox_bottom"] + 1)
                                            * height / old_height) - 1),
        }
        for key, value in numbers.items():
            pattern = rf'("{key}"\s*:\s*)-?\d+(?:\.\d+)?'
            metadata, count = re.subn(pattern, lambda match: match[1] + str(value),
                                      metadata)
            if count != 1:
                raise ValueError(f"Expected one {key} field in sprite metadata")

        for target, content in images.items():
            temporary = target.with_suffix(".png.tmp")
            temporary.write_bytes(content)
            temporary.replace(target)
        temporary = path.with_suffix(".yy.tmp")
        temporary.write_bytes(bom + metadata.encode("utf-8"))
        temporary.replace(path)
        return {"name": name, "width": width, "height": height,
                "frames": len(frame_ids), "layers": len(layer_ids)}

    def set_object_sprite(self, object_name: str, sprite_name: str) -> dict[str, str]:
        """Assign an existing sprite to an existing object."""
        obj = self._typed_resource(object_name, "GMObject")
        sprite = self._typed_resource(sprite_name, "GMSprite")
        path = self._inside_project(obj["path"])
        metadata = read_yy(path)
        metadata["spriteId"] = {"name": sprite_name, "path": sprite["path"]}
        _write_yy(path, metadata)
        return {"object": object_name, "sprite": sprite_name}

    def set_object_event(self, object_name: str, event_name: str, code: str) -> dict[str, str]:
        """Create or replace an object's Create, Step, Draw, or Draw GUI event."""
        events = {"Create": (0, 0), "Step": (3, 0),
                  "Draw": (8, 0), "Draw GUI": (8, 64)}
        if event_name not in events:
            raise ValueError("Supported editable events: Create, Step, Draw, Draw GUI")
        obj = self._typed_resource(object_name, "GMObject")
        path = self._inside_project(obj["path"])
        metadata = read_yy(path)
        event_type, event_num = events[event_name]
        if not any(event.get("eventType") == event_type and event.get("eventNum") == event_num
                   for event in metadata.get("eventList", [])):
            metadata.setdefault("eventList", []).append({
                "$GMEvent": "v1", "%Name": "", "collisionObjectId": None,
                "eventNum": event_num, "eventType": event_type, "isDnD": False,
                "name": "", "resourceType": "GMEvent", "resourceVersion": "2.0",
            })
            _write_yy(path, metadata)
        filename = f"Draw_{event_num}.gml" if event_type == 8 else f"{event_name}_0.gml"
        (path.parent / filename).write_text(code, encoding="utf-8")
        return {"object": object_name, "event": event_name}

    def remove_object_event(self, object_name: str, event_name: str) -> dict[str, str]:
        """Remove an object's Draw or Draw GUI event."""
        if event_name not in {"Draw", "Draw GUI"}:
            raise ValueError("Only Draw and Draw GUI removal is supported")
        event_num = 0 if event_name == "Draw" else 64
        obj = self._typed_resource(object_name, "GMObject")
        path = self._inside_project(obj["path"])
        metadata = read_yy(path)
        metadata["eventList"] = [event for event in metadata.get("eventList", [])
                                 if not (event.get("eventType") == 8 and
                                         event.get("eventNum") == event_num)]
        _write_yy(path, metadata)
        (path.parent / f"Draw_{event_num}.gml").unlink(missing_ok=True)
        return {"object": object_name, "event": event_name}

    def _typed_resource(self, name: str, kind: str) -> dict[str, str]:
        resource = self._resource_reference(name)
        if resource is None or read_yy(self._inside_project(resource["path"])).get("resourceType") != kind:
            raise ValueError(f"{kind} resource not found: {name}")
        return resource

    def _room(self, room_name: str) -> tuple[Path, dict[str, Any]]:
        room = self._resource_reference(room_name)
        if room is None:
            raise ValueError(f"Room not found: {room_name}")
        path = self._inside_project(room["path"])
        metadata = read_yy(path)
        if metadata.get("resourceType") != "GMRoom":
            raise ValueError(f"Room not found: {room_name}")
        return path, metadata

    def set_room_background(self, room_name: str, sprite_name: str) -> dict[str, str]:
        """Stretch a sprite across an existing room's background layer."""
        sprite = self._typed_resource(sprite_name, "GMSprite")
        path, room = self._room(room_name)
        layer = next((item for item in room.get("layers", [])
                      if item.get("resourceType") == "GMRBackgroundLayer"), None)
        if layer is None:
            raise ValueError(f"Room has no background layer: {room_name}")
        layer["spriteId"] = {"name": sprite_name, "path": sprite["path"]}
        layer["stretch"] = True
        layer["colour"] = 4294967295
        _write_yy(path, room)
        return {"room": room_name, "sprite": sprite_name}

    def create_room(
        self, name: str, template_room_name: str, layout_only: bool = False,
    ) -> dict[str, str]:
        """Create a room from another room's settings and supported layers."""
        name = _resource_name(name)
        if self._resource_exists(name):
            raise ValueError(f"Resource already exists: {name}")
        _, template = self._room(template_room_name)
        if template.get("creationCodeFile"):
            raise ValueError("Template room must have no creation code")
        if template.get("parentRoom") is not None:
            raise ValueError("Inherited rooms cannot be used as templates")
        for layer in template.get("layers", []):
            if layer.get("resourceType") not in {"GMRInstanceLayer", "GMRBackgroundLayer"}:
                raise ValueError("Template room contains an unsupported layer type")
            if not layout_only and (layer.get("instances") or layer.get("spriteId")):
                raise ValueError("Template room must have empty layers")
        if not layout_only and template.get("instanceCreationOrder"):
            raise ValueError("Template room must have no instances")

        if layout_only:
            template["instanceCreationOrder"] = []
            for layer in template["layers"]:
                if layer["resourceType"] == "GMRInstanceLayer":
                    layer["instances"] = []
                else:
                    layer["spriteId"] = None

        path = self.root / "rooms" / name
        if path.exists():
            raise ValueError(f"Room directory already exists: {path}")
        template["name"] = name
        template["%Name"] = name
        relative_path = f"rooms/{name}/{name}.yy"
        path.mkdir(parents=True)
        _write_yy(path / f"{name}.yy", template)
        _append_yy_array(self.file, "resources", {"id": {"name": name, "path": relative_path}})
        _append_yy_array(self.file, "RoomOrderNodes", {"roomId": {"name": name, "path": relative_path}})
        return {"name": name, "path": relative_path}

    def set_start_room(self, room_name: str) -> dict[str, str]:
        """Move an existing room to the first position in the project's room order."""
        self._room(room_name)
        project = read_yy(self.file)
        order = project.get("RoomOrderNodes", [])
        matches = [node for node in order if node.get("roomId", {}).get("name") == room_name]
        if len(matches) != 1:
            raise ValueError(f"Room order entry not found or ambiguous: {room_name}")
        project["RoomOrderNodes"] = matches + [node for node in order if node is not matches[0]]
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
        self, room_name: str, object_name: str, x: float, y: float,
        layer_name: str = "Instances",
    ) -> dict[str, Any]:
        """Place an existing object on an instance layer."""
        obj = self._resource_reference(object_name)
        if (obj is None or read_yy(self._inside_project(obj["path"]))
                .get("resourceType") != "GMObject"):
            raise ValueError(f"Object not found: {object_name}")
        path, room = self._room(room_name)
        layer = next((item for item in room.get("layers", []) if item.get("name") == layer_name
                      and item.get("resourceType") == "GMRInstanceLayer"), None)
        if layer is None:
            raise ValueError(f"Instance layer not found: {layer_name}")
        name = f"inst_{uuid.uuid4().hex[:8].upper()}"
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
        layer_index = sum(
            item.get("resourceType") == "GMRInstanceLayer"
            for item in room["layers"][:room["layers"].index(layer)]
        )
        _append_yy_array(path, "instances", instance, layer_index)
        _append_yy_array(path, "instanceCreationOrder", {
            "name": name, "path": str(path.relative_to(self.root)).replace("\\", "/")
        })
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
