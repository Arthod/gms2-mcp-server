"""Inspect and edit GameMaker project resources."""

from __future__ import annotations

import difflib
import hashlib
import math
import os
import re
import shutil
import tempfile
import uuid
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from typing import Any, Literal

from PIL import Image

from .events import event_description, event_identity, event_spec
from .fonts import font_family, font_metadata, font_ranges, font_size
from .included_files import (
    MAX_INCLUDED_BYTES,
    MAX_READ_TEXT_BYTES,
    included_entry,
    included_path,
    included_relative,
    replacement_revision,
    source_bytes,
    text_diff,
)
from .metadata import (
    _append_yy_array,
    _append_yy_array_source,
    _append_yy_arrays,
    _atomic_write,
    _check_unchanged,
    _creating_directory,
    _read_text_with_bom,
    _remove_yy_array_entry_source,
    _revision,
    _write_gml,
    _write_many,
    _write_yy,
    _yy_bytes,
    read_yy,
)
from .object_variables import (
    TYPE_NAMES,
    VariableType,
    VariableValue,
    variable_metadata,
    variable_value,
)
from .sounds import (
    PLAYBACK_MODES,
    sound_filename,
    sound_info,
    sound_metadata,
    sound_source,
)
from .sprites import (
    MASK_EDGES,
    MASK_MODES,
    MASK_SHAPES,
    MaskMode,
    MaskShape,
    _check_pixel_budget,
    _cleanup_sprite_frames,
    _scaled_sprite_geometry,
    _sprite_import_dimensions,
    _sprite_inputs,
    _write_sprite_frames,
    automatic_mask_bounds,
    inclusive_mask_bounds,
    png_size,
    sprite_metadata,
    visible_alpha_box,
)
from .tilemaps import (
    MAX_TILE_CELLS,
    check_tile_indices,
    decode_tiles,
    encode_tiles,
    tile_rectangle,
    tile_region_bounds,
    tileset_metadata,
)


@dataclass
class _DeletionPlan:
    directory: Path
    changes: dict[Path, bytes]
    originals: dict[Path, bytes]
    scanned: dict[Path, bytes]
    preview: dict[str, Any]

def _resource_name(name: str) -> str:
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", name):
        raise ValueError("Resource names must contain only letters, digits, and underscores")
    return name


def _finite_number(value: float, label: str) -> int | float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(f"{label} must be a finite number")
    return value


def _room_view(room: dict, index: int) -> dict:
    if type(index) is not int or not 0 <= index < 8:
        raise ValueError("View index must be an integer from 0 to 7")
    views = room.get("views", [])
    if index >= len(views) or not isinstance(views[index], dict):
        raise ValueError(f"Room view not found: {index}")
    view = views[index]
    if view.get("inherit"):
        raise ValueError(f"Room view inherits its settings: {index}")
    return view


def _room_view_settings(room: dict) -> dict:
    settings = room.get("viewSettings")
    if not isinstance(settings, dict) or settings.get("inheritViewSettings"):
        raise ValueError("View settings are missing or inherited")
    return settings


def _room_order_entries(
    nodes: list, path: str = "RoomOrderNodes",
    parents: tuple[tuple[list, dict], ...] = (),
) -> Iterator[tuple[list, dict, str, tuple[tuple[list, dict], ...]]]:
    """Walk room references inside room-order groups."""
    if not isinstance(nodes, list):
        raise ValueError(f"{path} must be an array")
    for index, node in enumerate(nodes):
        node_path = f"{path}[{index}]"
        if not isinstance(node, dict):
            raise ValueError(f"{node_path} must be an object")
        if "roomId" in node:
            yield nodes, node, f"{node_path}.roomId", parents
        elif "children" in node:
            yield from _room_order_entries(
                node["children"], f"{node_path}.children", (*parents, (nodes, node)),
            )
        else:
            raise ValueError(f"{node_path} needs roomId or children")


def _room_rectangle(x: int, y: int, width: int, height: int) -> None:
    if any(type(value) is not int for value in (x, y, width, height)):
        raise ValueError("Rectangle coordinates and dimensions must be integers")
    if width <= 0 or height <= 0:
        raise ValueError("Rectangle width and height must be positive")


def _room_layers(layers: list[dict], parent: str | None = None) -> Iterator[tuple[list[dict], dict, str | None]]:
    for layer in layers:
        yield layers, layer, parent
        yield from _room_layers(layer.get("layers", []), layer.get("name"))


def _room_layer(room: dict, name: str, kind: str | None = None) -> tuple[list[dict], dict]:
    matches = [(container, layer) for container, layer, _ in _room_layers(room.get("layers", []))
               if layer.get("name") == name and (kind is None or layer.get("resourceType") == kind)]
    if len(matches) != 1:
        raise ValueError(f"Room layer not found or ambiguous: {name}")
    return matches[0]


def _new_room_layer_container(
    room: dict, name: str, depth: int, parent_layer: str | None,
) -> list[dict]:
    _resource_name(name)
    if type(depth) is not int or not -16000 <= depth <= 16000:
        raise ValueError("Layer depth must be an integer from -16000 to 16000")
    layers = list(_room_layers(room.get("layers", [])))
    if any(layer.get("name") == name for _, layer, _ in layers):
        raise ValueError(f"Room layer already exists: {name}")
    if any(item.get("name") == name for _, layer, _ in layers
           for item in layer.get("instances", [])):
        raise ValueError(f"Layer name conflicts with an instance: {name}")
    if parent_layer is None:
        return room.setdefault("layers", [])
    return _room_layer(room, parent_layer)[1].setdefault("layers", [])


def _require_local_creation_order(room: dict) -> None:
    if room.get("inheritCreationOrder"):
        raise ValueError("Change inherited creation order in the parent room")


def _room_instance(room: dict, name: str) -> tuple[dict, dict]:
    matches = [(layer, instance) for _, layer, _ in _room_layers(room.get("layers", []))
               if layer.get("resourceType") == "GMRInstanceLayer"
               for instance in layer.get("instances", []) if instance.get("name") == name]
    if len(matches) != 1:
        raise ValueError(f"Instance not found or ambiguous: {name}")
    return matches[0]


def _room_sprite_element(room: dict, name: str) -> tuple[dict, dict]:
    matches = [(layer, asset) for _, layer, _ in _room_layers(room.get("layers", []))
               if layer.get("resourceType") == "GMRAssetLayer"
               for asset in layer.get("assets", [])
               if asset.get("resourceType") == "GMRSpriteGraphic" and asset.get("name") == name]
    if len(matches) != 1:
        raise ValueError(f"Sprite element not found or ambiguous: {name}")
    return matches[0]


def _tile_layer(room: dict, name: str) -> tuple[dict, int, int, list[int]]:
    layer = _room_layer(room, name, "GMRTileLayer")[1]
    if layer.get("inheritLayerSettings"):
        raise ValueError(f"Tile layer inherits its settings: {name}")
    width, height, cells = decode_tiles(layer.get("tiles"))
    return layer, width, height, cells


def _tile_set_name(layer: dict) -> str:
    reference = layer.get("tilesetId")
    if not isinstance(reference, dict) or not isinstance(reference.get("name"), str):
        raise ValueError(f"Tile layer has no valid tileset reference: {layer.get('name')}")
    return reference["name"]


def _event_metadata(event_type: int, event_num: int) -> dict[str, Any]:
    return {
        "$GMEvent": "v1", "%Name": "", "collisionObjectId": None,
        "eventNum": event_num, "eventType": event_type, "isDnD": False,
        "name": "", "resourceType": "GMEvent", "resourceVersion": "2.0",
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
            # Invalid project metadata, not a caller type error.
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
        """Report broken resource links, metadata shapes, and sprite images."""
        issues: list[dict[str, str]] = []
        project = read_yy(self.file)
        entries = project.get("resources", [])
        if not isinstance(entries, list):
            return {"resources": 0, "sprites": 0, "issues": [{
                "code": "invalid_metadata_shape", "resource": self.file.stem,
                "path": self.file.name, "field": "resources",
                "message": "Project resources must be an array",
            }]}
        references = [entry.get("id", entry) if isinstance(entry, dict) else entry
                      for entry in entries]
        seen: set[str] = set()
        loaded: dict[str, tuple[str, str, dict[str, Any]]] = {}
        sprites = 0
        for reference in references:
            name = reference.get("name") if isinstance(reference, dict) else None
            relative = reference.get("path") if isinstance(reference, dict) else None
            if not isinstance(name, str) or not isinstance(relative, str):
                issues.append({"resource": str(name), "path": str(relative),
                               "code": "invalid_resource_reference",
                               "message": "Invalid resource reference"})
                continue
            if name in seen:
                issues.append({"code": "duplicate_resource_name", "resource": name, "path": relative,
                               "message": "Duplicate resource name"})
            seen.add(name)
            try:
                path = self._inside_project(relative)
                metadata = read_yy(path)
            except ValueError as exc:
                issues.append({"code": "unreadable_resource_metadata", "resource": name, "path": relative,
                               "message": str(exc)})
                continue
            if metadata.get("name") != name:
                issues.append({"code": "resource_name_mismatch", "resource": name, "path": relative,
                               "message": "Metadata name differs from project reference"})
            kind = metadata.get("resourceType")
            if not isinstance(kind, str):
                issues.append({"code": "invalid_metadata_shape", "resource": name,
                               "path": relative, "field": "resourceType",
                               "message": "Resource type must be a string"})
                continue
            loaded.setdefault(name, (relative, kind, metadata))
            if kind == "GMScript":
                source = path.with_suffix(".gml")
                if not source.is_file():
                    issues.append({"code": "missing_script_source", "resource": name,
                                   "path": str(source.relative_to(self.root)),
                                   "message": "Missing script GML file"})
            if kind == "GMObject":
                events = metadata.get("eventList", [])
                if not isinstance(events, list):
                    issues.append({"code": "invalid_metadata_shape", "resource": name,
                                   "path": relative, "field": "eventList",
                                   "message": "Object eventList must be an array"})
                    events = []
                event_ids = set()
                for index, event in enumerate(events):
                    if not isinstance(event, dict):
                        issues.append({"code": "invalid_metadata_shape", "resource": name,
                                       "path": relative, "field": f"eventList[{index}]",
                                       "message": "Object event must be an object"})
                        continue
                    if type(event.get("eventType")) is not int or type(event.get("eventNum")) is not int:
                        issues.append({"code": "invalid_metadata_shape", "resource": name,
                                       "path": relative, "field": f"eventList[{index}]",
                                       "message": "Object event needs numeric eventType and eventNum"})
                        continue
                    filename = event_description(event)["filename"]
                    if filename:
                        if filename in event_ids:
                            issues.append({"code": "duplicate_object_event", "resource": name,
                                           "path": relative, "field": f"eventList[{index}]",
                                           "message": f"More than one event uses {filename}"})
                        event_ids.add(filename)
                        source = path.parent / filename
                        if not source.is_file():
                            issues.append({"code": "missing_event_source", "resource": name,
                                           "path": str(source.relative_to(self.root)),
                                           "message": "Missing object event GML file"})
            if kind == "GMSound":
                try:
                    sound = sound_filename(path.parent, metadata.get("soundFile"))
                    sound_info(str(sound))
                except (OSError, ValueError) as exc:
                    issues.append({"code": "invalid_sound_source", "resource": name,
                                   "path": relative, "field": "soundFile",
                                   "message": str(exc)})
                group = metadata.get("audioGroupId")
                groups = project.get("AudioGroups", [])
                if isinstance(groups, list) and groups:
                    names = {item.get("name") for item in groups if isinstance(item, dict)}
                    if not isinstance(group, dict) or group.get("name") not in names:
                        issues.append({"code": "invalid_sound_audio_group", "resource": name,
                                       "path": relative, "field": "audioGroupId",
                                       "message": "Sound audio group is not in the project"})
                if metadata.get("compression") == PLAYBACK_MODES["streamed"] \
                        and (not isinstance(group, dict)
                             or group.get("name") != "audiogroup_default"):
                    issues.append({"code": "invalid_sound_audio_group", "resource": name,
                                   "path": relative, "field": "audioGroupId",
                                   "message": "Streamed sound must use audiogroup_default"})
                if metadata.get("compression") not in PLAYBACK_MODES.values():
                    issues.append({"code": "invalid_sound_playback", "resource": name,
                                   "path": relative, "field": "compression",
                                   "message": "Unknown sound playback mode"})
            if kind != "GMSprite":
                continue
            sprites += 1
            size = (metadata.get("width"), metadata.get("height"))
            layers = metadata.get("layers", [])
            frames = metadata.get("frames", [])
            if not isinstance(frames, list) or not frames:
                issues.append({"code": "invalid_sprite_frames", "resource": name, "path": relative,
                               "message": "Sprite has no valid frame list"})
                continue
            if not isinstance(layers, list) or not layers:
                issues.append({"code": "invalid_sprite_layers", "resource": name, "path": relative,
                               "message": "Sprite has no valid layer list"})
                continue
            for frame in frames:
                frame_id = frame.get("name") if isinstance(frame, dict) else None
                if not isinstance(frame_id, str) or not re.fullmatch(r"[0-9a-fA-F-]{36}", frame_id):
                    issues.append({"code": "invalid_sprite_frame_id", "resource": name, "path": relative,
                                   "message": "Invalid sprite frame identifier"})
                    continue
                images = [path.parent / f"{frame_id}.png"]
                for layer in layers:
                    layer_id = layer.get("name") if isinstance(layer, dict) else None
                    if isinstance(layer_id, str) and re.fullmatch(r"[0-9a-fA-F-]{36}", layer_id):
                        images.append(path.parent / "layers" / frame_id / f"{layer_id}.png")
                    else:
                        issues.append({"code": "invalid_sprite_layer_id", "resource": name,
                                       "path": relative,
                                       "message": "Invalid sprite layer identifier"})
                for image in images:
                    try:
                        actual = png_size(image)
                        with Image.open(image) as decoded:
                            if decoded.format != "PNG":
                                raise ValueError("Image is not a PNG")
                            decoded.load()
                    except (OSError, ValueError, SyntaxError) as exc:
                        issues.append({"code": "unreadable_sprite_image", "resource": name,
                                       "path": str(image.relative_to(self.root)),
                                       "message": str(exc)})
                        continue
                    if actual != size:
                        issues.append({"code": "sprite_size_mismatch", "resource": name,
                                       "path": str(image.relative_to(self.root)),
                                       "message": f"PNG size {actual} differs from metadata {size}"})
        included = project.get("IncludedFiles", [])
        if not isinstance(included, list):
            issues.append({"code": "invalid_metadata_shape", "resource": self.file.stem,
                           "path": self.file.name, "field": "IncludedFiles",
                           "message": "IncludedFiles must be an array"})
        else:
            included_seen: set[str] = set()
            for index, entry in enumerate(included):
                try:
                    relative = included_relative(entry)
                    target = included_path(self.root, relative)
                    if relative.casefold() in included_seen:
                        raise ValueError("Duplicate case-insensitive Included File path")
                    included_seen.add(relative.casefold())
                    if not target.is_file():
                        raise ValueError("Included File source is missing")
                except ValueError as exc:
                    issues.append({"code": "invalid_included_file", "resource": self.file.stem,
                                   "path": self.file.name,
                                   "field": f"IncludedFiles[{index}]", "message": str(exc)})
        self._validate_resource_graph(project, loaded, issues)
        return {"resources": len(references), "sprites": sprites, "issues": issues}

    def _validate_resource_graph(
        self, project: dict[str, Any],
        loaded: dict[str, tuple[str, str, dict[str, Any]]],
        issues: list[dict[str, str]],
    ) -> None:
        """Check references between the resource types this server edits."""
        def issue(code: str, owner: str, path: str, field: str, message: str) -> None:
            issues.append({"code": code, "resource": owner, "path": path,
                           "field": field, "message": message})

        def check_ref(owner: str, path: str, field: str, value: Any, kind: str) -> None:
            if not isinstance(value, dict) or not isinstance(value.get("name"), str) \
                    or not isinstance(value.get("path"), str):
                issue("invalid_resource_reference", owner, path, field,
                      f"Expected a {kind} reference with name and path")
                return
            target_name, target_path = value["name"], value["path"]
            target = loaded.get(target_name)
            if target is None:
                issue("missing_resource_reference", owner, path, field,
                      f"Referenced {kind} {target_name!r} is missing or unreadable")
            elif target[1] != kind:
                issue("resource_type_mismatch", owner, path, field,
                      f"Referenced {target_name!r} is {target[1]}, expected {kind}")
            elif target_path != target[0]:
                issue("resource_path_mismatch", owner, path, field,
                      f"Referenced {target_name!r} uses {target_path!r}, expected {target[0]!r}")

        room_names = {name for name, (_, kind, _) in loaded.items() if kind == "GMRoom"}
        order = project.get("RoomOrderNodes", [])
        ordered: set[str] = set()
        try:
            for _, node, field, _ in _room_order_entries(order):
                room_id = node["roomId"]
                check_ref(self.file.stem, self.file.name, field, room_id, "GMRoom")
                if isinstance(room_id, dict) and isinstance(room_id.get("name"), str):
                    if room_id["name"] in ordered:
                        issue("duplicate_room_order", self.file.stem, self.file.name,
                              field, f"Room {room_id['name']!r} appears more than once")
                    ordered.add(room_id["name"])
        except ValueError as exc:
            issue("invalid_metadata_shape", self.file.stem, self.file.name,
                  "RoomOrderNodes", str(exc))
        for name in sorted(room_names - ordered):
            issue("room_missing_from_order", name, self.file.name, "RoomOrderNodes",
                  f"Room {name!r} is absent from RoomOrderNodes")

        object_parents: dict[str, str] = {}
        for name, (path, kind, metadata) in loaded.items():
            if kind == "GMObject":
                for field, target_kind in (("spriteId", "GMSprite"),
                                           ("spriteMaskId", "GMSprite"),
                                           ("parentObjectId", "GMObject")):
                    if metadata.get(field) is not None:
                        check_ref(name, path, field, metadata[field], target_kind)
                parent = metadata.get("parentObjectId")
                if isinstance(parent, dict) and isinstance(parent.get("name"), str):
                    target = loaded.get(parent["name"])
                    if target and target[1] == "GMObject" and parent.get("path") == target[0]:
                        object_parents[name] = parent["name"]
                events = metadata.get("eventList", [])
                for index, event in enumerate(events if isinstance(events, list) else []):
                    if isinstance(event, dict) and event.get("eventType") == 4:
                        check_ref(name, path, f"eventList[{index}].collisionObjectId",
                                  event.get("collisionObjectId"), "GMObject")
            elif kind == "GMRoom":
                self._validate_room_graph(name, path, metadata, loaded, check_ref, issue)
            elif kind == "GMTileSet":
                check_ref(name, path, "spriteId", metadata.get("spriteId"), "GMSprite")

        checked: set[str] = set()
        for name in object_parents:
            chain: dict[str, int] = {}
            current = name
            while current in object_parents and current not in checked:
                if current in chain:
                    cycle = list(chain)[chain[current]:]
                    issue("object_inheritance_cycle", current, loaded[current][0], "parentObjectId",
                          f"Object inheritance cycle: {' -> '.join([*cycle, current])}")
                    break
                chain[current] = len(chain)
                current = object_parents[current]
            checked.update(chain)

    def _validate_room_graph(
        self, name: str, path: str, room: dict[str, Any],
        loaded: dict[str, tuple[str, str, dict[str, Any]]],
        check_ref: Callable[[str, str, str, Any, str], None],
        issue: Callable[[str, str, str, str, str], None],
    ) -> None:
        instances: set[str] = set()
        sprite_elements: set[str] = set()
        layer_names: set[str] = set()

        def check_creation_source(relative: str, field: str, missing_code: str) -> None:
            relative = relative.replace("\\", "/").removeprefix("${project_dir}/")
            try:
                if (relative.startswith("/") or ":" in relative or ".." in relative.split("/")
                        or "\x00" in relative or not relative.lower().endswith(".gml")):
                    raise ValueError(f"Expected a project-relative GML path: {relative!r}")
                source = self._inside_project(relative)
            except (ValueError, OSError, RuntimeError) as exc:
                issue("invalid_creation_code_path", name, path, field, str(exc))
                return
            if not source.is_file():
                issue(missing_code, name, path, field, f"Missing creation code source: {relative}")

        if not room.get("inheritCode"):
            room_code = room.get("creationCodeFile", "")
            if not isinstance(room_code, str):
                issue("invalid_metadata_shape", name, path, "creationCodeFile",
                      "Room creation code path must be a string")
            elif room_code:
                check_creation_source(room_code, "creationCodeFile", "missing_room_creation_source")

        def walk(layers: Any, prefix: str) -> None:
            if not isinstance(layers, list):
                issue("invalid_metadata_shape", name, path, prefix, "Room layers must be an array")
                return
            for index, layer in enumerate(layers):
                field = f"{prefix}[{index}]"
                if not isinstance(layer, dict):
                    issue("invalid_metadata_shape", name, path, field, "Room layer must be an object")
                    continue
                layer_name = layer.get("name")
                if isinstance(layer_name, str):
                    if layer_name in layer_names:
                        issue("duplicate_room_layer_name", name, path, field + ".name",
                              f"Room layer {layer_name!r} appears more than once")
                    layer_names.add(layer_name)
                kind = layer.get("resourceType")
                if kind == "GMRInstanceLayer":
                    items = layer.get("instances", [])
                    if not isinstance(items, list):
                        issue("invalid_metadata_shape", name, path, field + ".instances",
                              "Layer instances must be an array")
                        items = []
                    for item_index, instance in enumerate(items):
                        item_field = f"{field}.instances[{item_index}]"
                        if not isinstance(instance, dict):
                            issue("invalid_metadata_shape", name, path, item_field,
                                  "Room instance must be an object")
                            continue
                        if isinstance(instance.get("name"), str):
                            instance_name = instance["name"]
                            if instance_name in instances:
                                issue("duplicate_room_instance_name", name, path,
                                      item_field + ".name",
                                      f"Room instance {instance_name!r} appears more than once")
                            instances.add(instance_name)
                        check_ref(name, path, item_field + ".objectId",
                                  instance.get("objectId"), "GMObject")
                        flag = instance.get("hasCreationCode", False)
                        code_field = item_field + ".hasCreationCode"
                        if type(flag) is not bool:
                            issue("invalid_metadata_shape", name, path, code_field,
                                  "Instance creation code flag must be a boolean")
                        elif flag and not instance.get("inheritCode"):
                            instance_name = instance.get("name")
                            if not isinstance(instance_name, str) or not re.fullmatch(
                                r"[A-Za-z_][A-Za-z0-9_]*", instance_name
                            ):
                                issue("invalid_creation_code_path", name, path, code_field,
                                      "Cannot derive creation code path from the instance name")
                            else:
                                directory = Path(path.replace("\\", "/")).parent
                                source = directory / f"InstanceCreationCode_{instance_name}.gml"
                                check_creation_source(source.as_posix(), code_field,
                                                      "missing_instance_creation_source")
                elif kind == "GMRBackgroundLayer" and layer.get("spriteId") is not None:
                    check_ref(name, path, field + ".spriteId", layer["spriteId"], "GMSprite")
                elif kind == "GMRAssetLayer":
                    assets = layer.get("assets", [])
                    if not isinstance(assets, list):
                        issue("invalid_metadata_shape", name, path, field + ".assets",
                              "Layer assets must be an array")
                        assets = []
                    for asset_index, asset in enumerate(assets):
                        asset_field = f"{field}.assets[{asset_index}]"
                        if not isinstance(asset, dict):
                            issue("invalid_metadata_shape", name, path, asset_field,
                                  "Room asset must be an object")
                        elif asset.get("resourceType") == "GMRSpriteGraphic":
                            element_name = asset.get("name")
                            if isinstance(element_name, str):
                                if element_name in sprite_elements:
                                    issue("duplicate_room_sprite_name", name, path,
                                          asset_field + ".name",
                                          f"Room sprite {element_name!r} appears more than once")
                                sprite_elements.add(element_name)
                            check_ref(name, path, asset_field + ".spriteId",
                                      asset.get("spriteId"), "GMSprite")
                elif kind == "GMRTileLayer":
                    reference = layer.get("tilesetId")
                    check_ref(name, path, field + ".tilesetId",
                              reference, "GMTileSet")
                    try:
                        _, _, cells = decode_tiles(layer.get("tiles"))
                    except ValueError as exc:
                        issue("invalid_tile_data", name, path, field + ".tiles", str(exc))
                    else:
                        if isinstance(reference, dict) and isinstance(reference.get("name"), str):
                            tileset = loaded.get(reference["name"])
                            if tileset and tileset[:2] == (reference.get("path"), "GMTileSet"):
                                try:
                                    check_tile_indices(cells, tileset[2].get("tile_count"))
                                except ValueError as exc:
                                    issue("invalid_tile_data", name, path, field + ".tiles", str(exc))
                walk(layer.get("layers", []), field + ".layers")

        walk(room.get("layers", []), "layers")
        order = room.get("instanceCreationOrder", [])
        if not isinstance(order, list):
            issue("invalid_metadata_shape", name, path, "instanceCreationOrder",
                  "Instance creation order must be an array")
        else:
            ordered: set[str] = set()
            for index, entry in enumerate(order):
                field = f"instanceCreationOrder[{index}]"
                if not isinstance(entry, dict) or not isinstance(entry.get("name"), str):
                    issue("invalid_metadata_shape", name, path, field,
                          "Creation-order entry must have an instance name")
                    continue
                instance_name = entry["name"]
                if instance_name in ordered:
                    issue("duplicate_instance_order", name, path, field,
                          f"Instance {instance_name!r} appears more than once")
                elif instance_name not in instances:
                    issue("stale_instance_order", name, path, field,
                          f"Instance {instance_name!r} is absent from room layers")
                ordered.add(instance_name)
            for instance_name in sorted(instances - ordered):
                issue("instance_missing_from_order", name, path, "instanceCreationOrder",
                      f"Instance {instance_name!r} is absent from creation order")
        views = room.get("views", [])
        if not isinstance(views, list):
            issue("invalid_metadata_shape", name, path, "views", "Room views must be an array")
        else:
            for index, view in enumerate(views):
                if not isinstance(view, dict):
                    issue("invalid_metadata_shape", name, path, f"views[{index}]",
                          "Room view must be an object")
                elif view.get("objectId") is not None:
                    check_ref(name, path, f"views[{index}].objectId",
                              view["objectId"], "GMObject")

    def get_resource(self, name: str) -> dict[str, Any]:
        """Get the .yy metadata for exactly one named resource."""
        resource = self._resource_reference(name)
        if resource is None:
            raise ValueError(f"Resource not found: {name}")
        return {"path": resource["path"], "metadata": read_yy(self._inside_project(resource["path"]))}

    def _included_file(self, relative_path: str) -> tuple[Path, dict[str, Any], dict[str, Any]]:
        included_path(self.root, relative_path)
        project = read_yy(self.file)
        entries = project.get("IncludedFiles", [])
        if not isinstance(entries, list):
            raise ValueError("IncludedFiles must be an array")
        matches = [entry for entry in entries
                   if included_relative(entry).casefold() == relative_path.casefold()]
        if len(matches) != 1:
            raise ValueError(f"Included File not found or ambiguous: {relative_path}")
        return included_path(self.root, included_relative(matches[0])), matches[0], project

    def list_included_files(self) -> list[dict[str, Any]]:
        """List registered Included Files and whether their source exists."""
        entries = read_yy(self.file).get("IncludedFiles", [])
        if not isinstance(entries, list):
            raise ValueError("IncludedFiles must be an array")
        result = []
        for entry in entries:
            relative = included_relative(entry)
            target = included_path(self.root, relative)
            exists = target.is_file()
            result.append({"path": relative, "exists": exists,
                           "bytes": target.stat().st_size if exists else None,
                           "copy_to_mask": entry.get("CopyToMask")})
        return sorted(result, key=lambda item: item["path"].casefold())

    def inspect_included_file(self, relative_path: str) -> dict[str, Any]:
        """Inspect one registered file's metadata and content fingerprint."""
        target, entry, _ = self._included_file(relative_path)
        digest = hashlib.sha256()
        with target.open("rb") as stream:
            for block in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(block)
        return {"path": included_relative(entry), "bytes": target.stat().st_size,
                "sha256": digest.hexdigest(),
                "copy_to_mask": entry.get("CopyToMask")}

    def read_included_text(self, relative_path: str) -> str:
        """Read a small UTF-8 Included File without returning binary data."""
        target, _, _ = self._included_file(relative_path)
        if target.stat().st_size > MAX_READ_TEXT_BYTES:
            raise ValueError("Included File text exceeds the 128 KiB read limit")
        try:
            content = target.read_bytes()
            if len(content) > MAX_READ_TEXT_BYTES:
                raise ValueError("Included File text exceeds the 128 KiB read limit")
            return content.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise ValueError(f"Included File is not UTF-8 text: {relative_path}") from exc

    def add_included_file(self, relative_path: str, source_path: str) -> dict[str, Any]:
        """Copy one source into datafiles and register it in the project."""
        target = included_path(self.root, relative_path)
        content = source_bytes(source_path)
        project = read_yy(self.file)
        entries = project.get("IncludedFiles", [])
        if not isinstance(entries, list):
            raise ValueError("IncludedFiles must be an array")
        if any(included_relative(entry).casefold() == relative_path.casefold()
               for entry in entries) or target.exists():
            raise ValueError(f"Included File already exists: {relative_path}")
        entry = included_entry(relative_path)
        created: list[Path] = []
        directory = target.parent
        while not directory.exists():
            created.append(directory)
            directory = directory.parent
        for folder in reversed(created):
            folder.mkdir()
        try:
            _write_many(
                {target: content, self.file: _yy_bytes({**project, "IncludedFiles": [*entries, entry]})},
                {target: None, self.file: project.original},
            )
        except Exception:
            for folder in created:
                try:
                    folder.rmdir()
                except OSError:
                    pass
            raise
        return {"path": relative_path, "bytes": len(content),
                "sha256": hashlib.sha256(content).hexdigest()}

    def preview_included_file_replacement(
        self, relative_path: str, source_path: str,
    ) -> dict[str, Any]:
        """Preview exact replacement bytes and return a guarded revision."""
        target, _, project = self._included_file(relative_path)
        if target.stat().st_size > MAX_INCLUDED_BYTES:
            raise ValueError("Included File exceeds the 32 MiB replacement limit")
        before = target.read_bytes()
        after = source_bytes(source_path)
        return {"path": relative_path, "before_bytes": len(before),
                "after_bytes": len(after),
                "before_sha256": hashlib.sha256(before).hexdigest(),
                "after_sha256": hashlib.sha256(after).hexdigest(),
                "diff": text_diff(before, after),
                "revision": replacement_revision(target.relative_to(self.root).as_posix(),
                                                 project.original, before, after)}

    def replace_included_file(
        self, relative_path: str, source_path: str, expected_revision: str,
    ) -> dict[str, Any]:
        """Replace only the file bytes if project, target, and source still match preview."""
        target, _, project = self._included_file(relative_path)
        if target.stat().st_size > MAX_INCLUDED_BYTES:
            raise ValueError("Included File exceeds the 32 MiB replacement limit")
        before = target.read_bytes()
        after = source_bytes(source_path)
        revision = replacement_revision(target.relative_to(self.root).as_posix(),
                                        project.original, before, after)
        if revision != expected_revision:
            raise ValueError("Included File changed since replacement preview")
        _check_unchanged({self.file: project.original})
        _atomic_write(target, after, expected=before)
        return {"path": relative_path, "bytes": len(after),
                "sha256": hashlib.sha256(after).hexdigest()}

    def _project_text_files(self) -> Iterator[Path]:
        order_file = self.file.with_suffix(".resource_order")
        for directory, subdirs, filenames in os.walk(self.root):
            subdirs[:] = sorted(name for name in subdirs
                                if name not in {".git", ".venv", "node_modules", "output"}
                                and (Path(directory) / name).resolve().is_relative_to(self.root))
            for filename in sorted(filenames):
                path = Path(directory) / filename
                if ((path.suffix.lower() in {".yy", ".yyp", ".gml"} or path == order_file)
                        and path.resolve().is_relative_to(self.root)):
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
    ) -> tuple[list[tuple[Path, Path, Path, Path]], list[tuple[Path, Path]], dict[Path, bytes],
               dict[Path, bytes], dict[Path, bytes], dict[str, Any]]:
        """Validate a rename and stage the same file edits used by preview and write."""
        if not isinstance(renames, dict) or not renames:
            raise ValueError("Provide at least one old-to-new resource name")
        if len(set(renames.values())) != len(renames):
            raise ValueError("Destination resource names must be unique")

        moves: list[tuple[Path, Path, Path, Path]] = []
        collision_filenames: dict[str, str] = {}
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
            if kind == "GMObject":
                collision_filenames[f"Collision_{old}.gml"] = f"Collision_{new}.gml"

        object_dirs = {
            path.parent for ref in self._resource_references()
            if isinstance(ref.get("path"), str)
            and (path := self._inside_project(ref["path"])).parent.parent == self.root / "objects"
        } if collision_filenames else set()
        collision_moves: list[tuple[Path, Path]] = []

        names = re.compile(r"(?<![A-Za-z0-9_])(?:"
                           + "|".join(re.escape(name) for name in sorted(renames, key=len, reverse=True))
                           + r")(?![A-Za-z0-9_])")
        changes: dict[Path, bytes] = {}
        scanned: dict[Path, bytes] = {}
        expected: dict[Path, bytes] = {}
        edits = []
        references = 0
        for path in self._project_text_files():
            bom, source, original = _read_text_with_bom(path)
            scanned[path] = original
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
            if path.parent in object_dirs and path.name in collision_filenames:
                filename = collision_filenames[path.name]
                if path.with_name(filename).exists():
                    raise ValueError(f"Collision event destination already exists: {path.with_name(filename)}")
                collision_moves.append((target, target.with_name(filename)))
                target = target.with_name(filename)
            if count or target != path:
                if target in changes:
                    raise ValueError(f"More than one file would move to {target}")
                changes[target] = bom + updated.encode("utf-8")
                expected[target] = original
                before = path.relative_to(self.root).as_posix()
                after = target.relative_to(self.root).as_posix()
                diff = "\n".join(difflib.unified_diff(
                    source.splitlines(), updated.splitlines(),
                    fromfile=before, tofile=after, lineterm="",
                ))
                edits.append({"before": before, "after": after,
                              "replacements": count, "diff": diff})

        result = {"resources": len(moves), "files": len(changes),
                  "revision": _revision(scanned, self.root, edit=["rename", renames]),
                  "references": references,
                  "moves": [{"before": old_dir.relative_to(self.root).as_posix(),
                             "after": new_dir.relative_to(self.root).as_posix()}
                            for old_dir, new_dir, _, _ in moves],
                  "edits": edits}
        return moves, collision_moves, changes, expected, scanned, result

    def preview_resource_renames(self, renames: dict[str, str]) -> dict[str, Any]:
        """Show exact text diffs and directory moves without changing the project."""
        _, _, _, _, _, result = self._plan_resource_renames(renames)
        return result

    def rename_resources(self, renames: dict[str, str], expected_revision: str) -> dict:
        """Rename sprites and objects using the same plan exposed by preview."""
        moves, collision_moves, changes, expected, scanned, result = self._plan_resource_renames(renames)
        if expected_revision != result["revision"]:
            raise ValueError("Project or requested renames changed since the rename preview; preview again")
        _check_unchanged(scanned)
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
            for source, target in collision_moves:
                _check_unchanged({source: expected[target], target: None})
                source.rename(target)
                moved_files.append((source, target))
            _write_many(changes, expected)
        except Exception:
            for old_file, new_file in reversed(moved_files):
                new_file.rename(old_file)
            for old_dir, new_dir in reversed(moved_dirs):
                new_dir.rename(old_dir)
            raise
        return result

    def _plan_resource_deletion(self, name: str) -> _DeletionPlan:
        """Stage project-list edits and find conservative text references."""
        _resource_name(name)
        reference = self._resource_reference(name)
        if reference is None:
            raise ValueError(f"Resource not found: {name}")
        metadata_path = self._inside_project(reference["path"])
        directory = metadata_path.parent
        if (directory.name != name or metadata_path.stem != name
                or directory.parent.parent != self.root or not metadata_path.is_file()):
            raise ValueError(f"Unexpected resource layout: {reference['path']}")
        kind = read_yy(metadata_path).get("resourceType", "unknown")
        resource_path = reference["path"].replace("\\", "/")

        project = read_yy(self.file)
        resources = project.get("resources")
        if not isinstance(resources, list):
            raise ValueError("Project resources must be an array")
        project["resources"] = [entry for entry in resources
                                if entry.get("id", entry).get("name") != name]
        if len(project["resources"]) != len(resources) - 1:
            raise ValueError(f"Expected one project entry for {name}")
        if kind == "GMRoom":
            order = project.get("RoomOrderNodes", [])
            for container, node, _, _ in list(_room_order_entries(order)):
                room_id = node.get("roomId")
                if isinstance(room_id, dict) and room_id.get("path") == resource_path:
                    container.remove(node)

        changes = {self.file: _yy_bytes(project)}
        originals = {self.file: project.original}
        order_file = self.file.with_suffix(".resource_order")
        if order_file.is_file():
            order = read_yy(order_file)
            entries = order.get("ResourceOrderSettings", [])
            if not isinstance(entries, list):
                raise ValueError("ResourceOrderSettings must be an array")
            order["ResourceOrderSettings"] = [entry for entry in entries
                                               if entry.get("path") != resource_path]
            if len(order["ResourceOrderSettings"]) != len(entries):
                changes[order_file] = _yy_bytes(order)
                originals[order_file] = order.original

        scanned: dict[Path, bytes] = {}
        text_suffixes = {".yy", ".yyp", ".gml", ".resource_order", ".json",
                         ".txt", ".csv", ".xml", ".fsh", ".vsh"}
        for folder, subdirs, filenames in os.walk(self.root):
            subdirs[:] = sorted(subdir for subdir in subdirs
                                if subdir not in {".git", ".venv", "node_modules", "output"})
            for filename in sorted(filenames):
                path = Path(folder) / filename
                if path.suffix.lower() in text_suffixes and not path.is_relative_to(directory):
                    if path.is_symlink() or not path.resolve().is_relative_to(self.root):
                        raise ValueError(f"Cannot inspect linked project text file: {path}")
                    scanned[path] = path.read_bytes()
        if self.file not in scanned:
            raise ValueError("Project file was not included in dependency scan")
        if order_file.is_file() and order_file not in scanned:
            raise ValueError("Resource order file was not included in dependency scan")

        owned_files = []
        for path in sorted(directory.rglob("*")):
            if path.is_symlink():
                raise ValueError(f"Cannot delete a resource containing a symlink: {path}")
            if path.is_file():
                scanned[path] = path.read_bytes()
                owned_files.append(path.relative_to(self.root).as_posix())

        identifier = re.compile(rf"(?<![A-Za-z0-9_]){re.escape(name)}(?![A-Za-z0-9_])")
        blockers = []
        for path, original in scanned.items():
            if path.is_relative_to(directory):
                continue
            content = changes.get(path, original)
            try:
                source = content.decode("utf-8-sig")
            except UnicodeDecodeError:
                blockers.append({"path": path.relative_to(self.root).as_posix(),
                                 "line": 0, "text": "Cannot inspect non-UTF-8 text"})
                continue
            for line_number, line in enumerate(source.splitlines(), 1):
                if identifier.search(line) or resource_path in line:
                    blockers.append({"path": path.relative_to(self.root).as_posix(),
                                     "line": line_number, "text": line.strip()[:240]})
        if kind == "GMRoom" and not any(_room_order_entries(project.get("RoomOrderNodes", []))):
            blockers.append({"path": self.file.name, "line": 0,
                             "text": "Cannot delete the project's final room"})

        preview = {"name": name, "type": kind, "path": resource_path,
                   "files": owned_files, "project_files": [
                       path.relative_to(self.root).as_posix() for path in changes],
                   "blockers": blockers, "can_delete": not blockers,
                   "revision": _revision(scanned, self.root, edit=["delete", name])}
        return _DeletionPlan(directory, changes, originals, scanned, preview)

    def preview_resource_deletion(self, name: str) -> dict[str, Any]:
        """List the asset files and references that would prevent deletion."""
        return self._plan_resource_deletion(name).preview

    def delete_resource(self, name: str, expected_revision: str) -> dict[str, Any]:
        """Remove an unreferenced asset only if its reviewed snapshot still matches."""
        plan = self._plan_resource_deletion(name)
        if expected_revision != plan.preview["revision"]:
            raise ValueError("Project or deletion target changed since the deletion preview; preview again")
        if plan.preview["blockers"]:
            raise ValueError(f"Resource still has {len(plan.preview['blockers'])} references: {name}")
        _check_unchanged(plan.scanned)
        before = {tuple(sorted(issue.items())) for issue in self.validate_project()["issues"]}
        staging = Path(tempfile.mkdtemp(prefix=f".{name}.delete-", dir=plan.directory.parent))
        moved = staging / name
        try:
            plan.directory.rename(moved)
            try:
                _write_many(plan.changes, plan.originals)
                after = {tuple(sorted(issue.items()))
                         for issue in self.validate_project()["issues"]}
                if after - before:
                    raise ValueError(f"Deleting {name} would introduce project validation issues")
            except Exception:
                if all(path.read_bytes() == content for path, content in plan.changes.items()):
                    _write_many(plan.originals, plan.changes)
                raise
        except Exception:
            if moved.exists():
                moved.rename(plan.directory)
            staging.rmdir()
            raise
        try:
            shutil.rmtree(staging)
        except OSError as exc:
            raise ValueError(
                f"Resource was removed from the project, but staged files remain at {staging}"
            ) from exc
        return {"name": name, "path": plan.preview["path"],
                "files_deleted": len(plan.preview["files"])}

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
        bom, source, project_original = _read_text_with_bom(self.file)
        source = _append_yy_array_source(source, self.file,
                                         "Folders", folder, 0)
        changes[self.file] = bom + source.encode("utf-8")
        expected = {self.file: project_original}

        order_file = self.file.with_suffix(".resource_order")
        if order_file.exists():
            order_entries = read_yy(order_file).get("FolderOrderSettings", [])
            siblings = [item["order"] for item in order_entries
                        if item["path"].rsplit("/", 1)[0] == path.rsplit("/", 1)[0]]
            entry = {"name": name, "order": max(siblings, default=0) + 1,
                     "path": path}
            bom, source, order_original = _read_text_with_bom(order_file)
            source = _append_yy_array_source(source, order_file,
                                             "FolderOrderSettings", entry, 0)
            changes[order_file] = bom + source.encode("utf-8")
            expected[order_file] = order_original
        _write_many(changes, expected)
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
        bom, source, project_original = _read_text_with_bom(self.file)
        source = _remove_yy_array_entry_source(source,
                                               "folderPath", path)
        changes = {self.file: bom + source.encode("utf-8")}
        expected = {self.file: project_original}
        order_file = self.file.with_suffix(".resource_order")
        if order_file.exists():
            order = read_yy(order_file)
            if any(item.get("path") == path for item in order.get("FolderOrderSettings", [])):
                bom, source, order_original = _read_text_with_bom(order_file)
                source = _remove_yy_array_entry_source(source,
                                                       "path", path)
                changes[order_file] = bom + source.encode("utf-8")
                expected[order_file] = order_original
        _write_many(changes, expected)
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

    def set_sprite_collision_mask(
        self, name: str, shape: MaskShape, mode: MaskMode,
        bounds: list[int] | None = None, tolerance: int | None = None,
    ) -> dict[str, Any]:
        sprite, data = self._typed_resource_data(name, "GMSprite")
        if data.get("type", 0) != 0:
            raise ValueError("Collision mask editing requires a bitmap sprite")
        if shape not in MASK_SHAPES or mode not in MASK_MODES:
            raise ValueError("Unknown collision mask shape or bounds mode")
        if tolerance is None:
            tolerance = data.get("collisionTolerance", 0)
        if type(tolerance) is not int or not 0 <= tolerance <= 255:
            raise ValueError("Collision mask tolerance must be an integer from 0 to 255")

        width, height = data["width"], data["height"]
        path = self._inside_project(sprite["path"])
        if mode == "manual":
            if bounds is None or len(bounds) != 4 or any(type(edge) is not int for edge in bounds):
                raise ValueError("Manual bounds require four integer edges: left, top, right, bottom")
            left, top, right, bottom = bounds
            if not (0 <= left <= right < width and 0 <= top <= bottom < height):
                raise ValueError("Manual collision bounds must be ordered and inside the sprite")
        else:
            if bounds is not None:
                raise ValueError("Explicit bounds are only accepted in manual mode")
            bounds = ([0, 0, width - 1, height - 1] if mode == "full_image"
                      else automatic_mask_bounds(path.parent, data, tolerance))
        data.update(bboxMode=MASK_MODES[mode], collisionKind=MASK_SHAPES[shape],
                    collisionTolerance=tolerance)
        data.update({f"bbox_{edge}": value for edge, value in zip(MASK_EDGES, bounds)})
        _write_yy(path, data)
        return {"name": name, "shape": shape, "mode": mode, "bounds": bounds, "tolerance": tolerance}

    def read_gml(self, relative_path: str) -> str:
        """Read GML with its original line endings and without a UTF-8 BOM."""
        _, source, _ = _read_text_with_bom(self._gml_file(relative_path))
        return source

    def replace_gml(self, relative_path: str, old: str, new: str) -> dict[str, str]:
        """Replace one exact GML snippet, preserving its surrounding formatting."""
        self.replace_gml_batch([{
            "relative_path": relative_path, "old": old, "new": new,
        }])
        return {"path": relative_path}

    def replace_gml_batch(
        self, edits: list[dict[str, str]], dry_run: bool = False,
        expected_revision: str | None = None,
    ) -> dict[str, Any]:
        """Validate every exact replacement before writing any GML file."""
        if not edits:
            raise ValueError("At least one GML replacement is required")
        staged: dict[Path, tuple[bytes, str]] = {}
        originals: dict[Path, bytes] = {}
        replacements = []
        for edit in edits:
            relative_path = edit["relative_path"]
            old, new = edit["old"], edit["new"]
            path = self._gml_file(relative_path)
            if not old:
                raise ValueError("Old GML snippet must not be empty")
            if path not in staged:
                bom, source, original = _read_text_with_bom(path)
                staged[path] = (bom, source)
                originals[path] = original
            bom, source = staged[path]
            count = source.count(old)
            if count != 1:
                raise ValueError(
                    f"Expected one matching GML snippet in {relative_path}; found {count}"
                )
            staged[path] = (bom, source.replace(old, new, 1))
            replacements.append((path.relative_to(self.root).as_posix(), old, new))
        revision = _revision(originals, self.root, edit=["gml", replacements])
        if not dry_run:
            if expected_revision is not None and expected_revision != revision:
                raise ValueError("GML files or requested replacements changed since the dry run; preview again")
            _write_many({path: bom + source.encode("utf-8")
                         for path, (bom, source) in staged.items()}, originals)
        return {"files": len(staged), "replacements": len(edits), "revision": revision}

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
        script, metadata = self._typed_resource_data(name, "GMScript")
        if metadata.get("isDnD"):
            raise ValueError(f"Cannot replace GML Visual script code: {name}")
        source = self._inside_project(script["path"]).with_suffix(".gml")
        _write_gml(source, code)
        return {"name": name, "path": str(source.relative_to(self.root)).replace("\\", "/")}

    def inspect_font(self, name: str) -> dict[str, Any]:
        """Inspect one font's source settings and glyph regeneration state."""
        reference, data = self._typed_resource_data(name, "GMFont")
        path = self._inside_project(reference["path"])
        return {
            "name": name, "family": data.get("fontName"), "size": data.get("size"),
            "bold": data.get("bold"), "italic": data.get("italic"),
            "anti_alias": data.get("AntiAlias"), "ranges": data.get("ranges", []),
            "texture_group": (data.get("textureGroupId") or {}).get("name"),
            "glyph_count": len(data.get("glyphs", {})),
            "cached_atlas_exists": (path.parent / f"{name}.png").is_file(),
            "regeneration_requested": data.get("regenerateBitmap", False),
        }

    def create_font(self, name: str, family: str, size: float) -> dict[str, Any]:
        """Create a font resource using an installed font family."""
        family = font_family(family)
        size = font_size(size)
        directory = self._new_resource_directory(name, "fonts")
        relative_path = f"fonts/{name}/{name}.yy"
        with _creating_directory(directory):
            _write_yy(directory / f"{name}.yy", font_metadata(name, family, size))
            _append_yy_array(self.file, "resources", {"id": {"name": name, "path": relative_path}})
        return {"name": name, "path": relative_path, "family": family,
                "size": size, "regeneration_requested": True}

    def _editable_font(self, name: str) -> tuple[Path, dict[str, Any]]:
        reference, data = self._typed_resource_data(name, "GMFont")
        if not data.get("canGenerateBitmap", True):
            raise ValueError(f"Font cannot regenerate its bitmap: {name}")
        return self._inside_project(reference["path"]), data

    def _set_font_fields(self, name: str, fields: dict[str, Any]) -> None:
        path, data = self._editable_font(name)
        data.update(fields)
        data["regenerateBitmap"] = True
        _write_yy(path, data)

    def set_font_family(self, name: str, family: str) -> dict[str, Any]:
        """Choose an installed family for an existing font."""
        family = font_family(family)
        self._set_font_fields(name, {"fontName": family})
        return {"name": name, "family": family, "regeneration_requested": True}

    def set_font_size(self, name: str, size: float) -> dict[str, Any]:
        """Set one font's point size."""
        size = font_size(size)
        self._set_font_fields(name, {"size": size})
        return {"name": name, "size": size, "regeneration_requested": True}

    def set_font_style(self, name: str, bold: bool, italic: bool) -> dict[str, Any]:
        """Set one font's bold and italic style."""
        if type(bold) is not bool or type(italic) is not bool:
            raise ValueError("Bold and italic must be booleans")
        style = "Bold Italic" if bold and italic else "Bold" if bold else "Italic" if italic else "Regular"
        self._set_font_fields(name, {"bold": bold, "italic": italic, "styleName": style})
        return {"name": name, "bold": bold, "italic": italic,
                "regeneration_requested": True}

    def set_font_antialiasing(self, name: str, enabled: bool) -> dict[str, Any]:
        """Enable or disable anti-aliasing for one font."""
        if type(enabled) is not bool:
            raise ValueError("Enabled must be a boolean")
        self._set_font_fields(name, {"AntiAlias": int(enabled)})
        return {"name": name, "enabled": enabled, "regeneration_requested": True}

    def set_font_character_ranges(
        self, name: str, ranges: list[dict[str, int]],
    ) -> dict[str, Any]:
        """Replace the Unicode ranges rendered into one font."""
        ranges = font_ranges(ranges)
        self._set_font_fields(name, {"ranges": ranges})
        return {"name": name, "ranges": ranges, "regeneration_requested": True}

    def set_font_texture_group(self, name: str, group_name: str) -> dict[str, str]:
        """Assign one font to an existing texture group."""
        project = read_yy(self.file)
        matches = [group for group in project.get("TextureGroups", [])
                   if group.get("name") == group_name]
        if len(matches) != 1:
            raise ValueError(f"Texture group not found or ambiguous: {group_name}")
        path, data = self._editable_font(name)
        data["textureGroupId"] = {"name": group_name, "path": f"texturegroups/{group_name}"}
        _write_yy(path, data)
        return {"name": name, "texture_group": group_name}

    def inspect_sound(self, name: str) -> dict[str, Any]:
        """Inspect stored sound settings and the actual imported audio file."""
        reference, data = self._typed_resource_data(name, "GMSound")
        directory = self._inside_project(reference["path"]).parent
        source = sound_filename(directory, data.get("soundFile"))
        actual = sound_info(str(source))
        return {
            "name": name, "path": reference["path"],
            "source": source.relative_to(self.root).as_posix(),
            "duration": data.get("duration"), "actual_duration": actual["duration"],
            "channels": actual["channels"], "source_sample_rate": actual["sample_rate"],
            "bytes": actual["bytes"], "volume": data.get("volume"),
            "playback_mode": next((key for key, value in PLAYBACK_MODES.items()
                                   if value == data.get("compression")), None),
            "audio_group": (data.get("audioGroupId") or {}).get("name"),
            "export_sample_rate": data.get("sampleRate"),
            "export_bit_rate": data.get("bitRate"),
        }

    def create_sound(self, name: str, source_path: str) -> dict[str, Any]:
        """Import one WAV, MP3, or OGG file as a new sound asset."""
        source, content, details = sound_source(source_path)
        directory = self._new_resource_directory(name, "sounds")
        filename = name + source.suffix.lower()
        relative = f"sounds/{name}/{name}.yy"
        metadata = sound_metadata(name, filename, details["duration"])
        with _creating_directory(directory):
            _atomic_write(directory / filename, content, expected=None)
            _write_yy(directory / f"{name}.yy", metadata)
            _append_yy_array(self.file, "resources", {"id": {"name": name, "path": relative}})
        return {"name": name, "path": relative, "duration": details["duration"],
                "source": f"sounds/{name}/{filename}"}

    def replace_sound_file(self, name: str, source_path: str) -> dict[str, Any]:
        """Stage new audio before switching metadata; retain externally changed old files."""
        reference, data = self._typed_resource_data(name, "GMSound")
        metadata_path = self._inside_project(reference["path"])
        old_path = sound_filename(metadata_path.parent, data.get("soundFile"))
        old_content = old_path.read_bytes()
        source, content, details = sound_source(source_path)
        filename = f"{name}_{uuid.uuid4().hex}{source.suffix.lower()}"
        new_path = metadata_path.parent / filename
        data["soundFile"] = filename
        data["duration"] = details["duration"]
        _atomic_write(new_path, content, expected=None)
        try:
            _write_yy(metadata_path, data)
        except Exception:
            try:
                _check_unchanged({new_path: content})
                new_path.unlink()
            except (OSError, ValueError) as cleanup_error:
                raise ValueError(f"Sound replacement failed; staged file needs cleanup: {new_path}") \
                    from cleanup_error
            raise
        pending = []
        try:
            _check_unchanged({old_path: old_content})
            old_path.unlink()
        except (OSError, ValueError):
            pending.append(old_path.relative_to(self.root).as_posix())
        return {"name": name, "source": new_path.relative_to(self.root).as_posix(),
                "duration": details["duration"], "cleanup_pending": pending}

    def set_sound_volume(self, name: str, volume: float) -> dict[str, Any]:
        """Set asset-level gain from zero to one."""
        _finite_number(volume, "Volume")
        if not 0 <= volume <= 1:
            raise ValueError("Volume must be between 0 and 1")
        reference, data = self._typed_resource_data(name, "GMSound")
        data["volume"] = volume
        _write_yy(self._inside_project(reference["path"]), data)
        return {"name": name, "volume": volume}

    def set_sound_playback_mode(self, name: str, mode: str) -> dict[str, Any]:
        """Choose uncompressed, compressed, uncompress-on-load, or streamed audio."""
        if not isinstance(mode, str) or mode not in PLAYBACK_MODES:
            raise ValueError(f"Playback mode must be one of: {', '.join(PLAYBACK_MODES)}")
        reference, data = self._typed_resource_data(name, "GMSound")
        if mode == "streamed" and (data.get("audioGroupId") or {}).get("name") != "audiogroup_default":
            raise ValueError("Move sound to audiogroup_default before enabling streaming")
        data["compression"] = PLAYBACK_MODES[mode]
        _write_yy(self._inside_project(reference["path"]), data)
        return {"name": name, "playback_mode": mode}

    def set_sound_audio_group(self, name: str, group_name: str) -> dict[str, Any]:
        """Assign an existing project audio group to a non-streamed sound."""
        project = read_yy(self.file)
        groups = project.get("AudioGroups", [])
        if not isinstance(groups, list) or not any(
            isinstance(group, dict) and group.get("name") == group_name for group in groups
        ):
            raise ValueError(f"Audio group not found: {group_name}")
        reference, data = self._typed_resource_data(name, "GMSound")
        if data.get("compression") == PLAYBACK_MODES["streamed"] \
                and group_name != "audiogroup_default":
            raise ValueError("Streamed sounds must use audiogroup_default")
        data["audioGroupId"] = {"name": group_name, "path": f"audiogroups/{group_name}"}
        _write_yy(self._inside_project(reference["path"]), data)
        return {"name": name, "audio_group": group_name}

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
        self, name: str, image_paths: list[str], fps: float,
        target_width: int | None = None, target_height: int | None = None,
        trim_transparent: bool = False,
    ) -> dict[str, Any]:
        """Import same-size PNG frames as a centered sprite."""
        if fps is None:
            raise ValueError("Specify sprite playback speed in FPS")
        directory = self._new_resource_directory(name, "sprites")
        sources, width, height = _sprite_inputs(image_paths, fps)
        source_size = (width, height)
        width, height, target_size, crop_bounds = _sprite_import_dimensions(
            sources, width, height, trim_transparent, target_width, target_height
        )
        frame_ids = [str(uuid.uuid4()) for _ in sources]
        metadata = sprite_metadata(name, width, height, frame_ids, fps)
        layer_id = metadata["layers"][0]["name"]
        relative_path = f"sprites/{name}/{name}.yy"
        with _creating_directory(directory):
            _write_sprite_frames(
                directory, sources, frame_ids, layer_id, source_size, target_size, crop_bounds
            )
            bounds = automatic_mask_bounds(directory, metadata, metadata["collisionTolerance"])
            metadata.update({f"bbox_{edge}": value for edge, value in zip(MASK_EDGES, bounds)})
            _write_yy(directory / f"{name}.yy", metadata)
            _append_yy_array(self.file, "resources", {"id": {"name": name, "path": relative_path}})
        return {"name": name, "path": relative_path, "width": width,
                "height": height, "frames": len(frame_ids), "origin": "center"}

    def create_sprite_from_sheet(
        self, name: str, image_path: str, columns: int, rows: int,
        fps: float, target_width: int | None = None,
        target_height: int | None = None,
        trim_transparent: bool = False,
    ) -> dict[str, Any]:
        """Import grid cells from a PNG sheet as frames, in row-major order."""
        if (type(columns) is not int or type(rows) is not int
                or columns < 1 or rows < 1 or columns * rows > 32):
            raise ValueError("A sprite sheet needs 1 to 32 grid cells")
        source = Path(image_path).expanduser().resolve()
        width, height = png_size(source)
        if width % columns or height % rows:
            raise ValueError("Sprite sheet dimensions must divide evenly into grid cells")
        cell_width, cell_height = width // columns, height // rows
        if cell_width < 1 or cell_height < 1:
            raise ValueError("Sprite sheet cells must have positive dimensions")
        with tempfile.TemporaryDirectory() as temporary, Image.open(source) as sheet:
            frames = []
            for row in range(rows):
                for column in range(columns):
                    left = column * cell_width
                    top = row * cell_height
                    frame_path = Path(temporary) / f"frame_{row}_{column}.png"
                    sheet.crop((left, top, left + cell_width, top + cell_height)).save(frame_path)
                    frames.append(str(frame_path))
            return self.create_sprite(
                name, frames, fps, target_width, target_height, trim_transparent
            )

    def create_sprite_from_region(
        self, name: str, image_path: str, left: int, top: int,
        width: int, height: int, fps: float, target_width: int | None = None,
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
                name, [str(frame)], fps, target_width=target_width,
                target_height=target_height, trim_transparent=trim_transparent,
            )

    def _check_tileset_source_edit(self, name: str, data: dict, width: int, height: int, frames: int) -> None:
        if (width, height) == (data["width"], data["height"]) and frames == 1:
            return
        for ref in self._resource_references():
            path = ref.get("path")
            if not isinstance(path, str):
                continue
            resource = read_yy(self._inside_project(path))
            sprite = resource.get("spriteId")
            if (resource.get("resourceType") == "GMTileSet"
                    and isinstance(sprite, dict) and sprite.get("name") == name):
                raise ValueError(f"Tileset {ref.get('name')} requires sprite {name} to keep its dimensions and one frame")

    def replace_sprite_frames(
        self, name: str, image_paths: list[str],
        trim_transparent: bool = False,
        target_width: int | None = None, target_height: int | None = None,
    ) -> dict[str, Any]:
        """Replace PNG frames while preserving the sprite's other settings."""
        sprite, old = self._typed_resource_data(name, "GMSprite")
        sources, width, height = _sprite_inputs(image_paths, None)
        source_size = (width, height)
        width, height, target_size, crop_bounds = _sprite_import_dimensions(
            sources, width, height, trim_transparent, target_width, target_height
        )
        self._check_tileset_source_edit(name, old, width, height, len(sources))
        path = self._inside_project(sprite["path"])
        old_frames = [frame["name"] for frame in old.get("frames", [])]
        old_layers = [layer["name"] for layer in old.get("layers", [])]
        if len(old_layers) != 1:
            raise ValueError("Frame replacement requires exactly one image layer")
        if not old_frames or any(not re.fullmatch(r"[0-9a-fA-F-]{36}", value)
               for value in old_frames + old_layers):
            raise ValueError("Sprite contains an invalid frame or layer identifier")
        old_images = {}
        for frame_id in old_frames:
            for image in (path.parent / f"{frame_id}.png",
                          path.parent / "layers" / frame_id / f"{old_layers[0]}.png"):
                old_images[image] = image.read_bytes()
        tracks = [track for track in old["sequence"]["tracks"]
                  if track.get("resourceType") == "GMSpriteFramesTrack"]
        if len(tracks) != 1:
            raise ValueError("Frame replacement requires exactly one sprite frames track")
        if old.get("nineSlice") is not None and (width, height) != (old["width"], old["height"]):
            raise ValueError("Replacement frames must keep the dimensions of a sprite with Nine Slice settings")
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

        try:
            _write_sprite_frames(
                path.parent, sources, frame_ids, layer_id, source_size, target_size, crop_bounds
            )
            mode = old.get("bboxMode", MASK_MODES["automatic"])
            if mode == MASK_MODES["automatic"]:
                bounds = automatic_mask_bounds(path.parent, old, old.get("collisionTolerance", 0))
            elif mode == MASK_MODES["full_image"]:
                bounds = [0, 0, width - 1, height - 1]
            else:
                bounds = None
            if bounds is not None:
                old.update({f"bbox_{edge}": value for edge, value in zip(MASK_EDGES, bounds)})
            _write_yy(path, old)
        except Exception as exc:
            pending = _cleanup_sprite_frames(path.parent, frame_ids, [layer_id])
            if pending:
                raise ValueError(
                    f"Sprite replacement failed; staged files need cleanup: {pending}"
                ) from exc
            raise

        pending = _cleanup_sprite_frames(path.parent, old_frames, old_layers, old_images)
        return {"name": name, "path": sprite["path"], "width": width,
                "height": height, "frames": len(frame_ids),
                "origin": "custom" if old["origin"] == 9 else "preserved",
                "cleanup_pending": pending}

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
        if data.get("nineSlice") is not None and (width, height) != (old_width, old_height):
            raise ValueError("Cannot change dimensions of a sprite with Nine Slice settings")
        frame_ids = [frame["name"] for frame in data["frames"]]
        layer_ids = [layer["name"] for layer in data["layers"]]
        self._check_tileset_source_edit(name, data, width, height, len(frame_ids))
        if not frame_ids or not layer_ids or any(
            not re.fullmatch(r"[0-9a-fA-F-]{36}", value)
            for value in frame_ids + layer_ids
        ):
            raise ValueError("Sprite frames or layers have invalid identifiers")
        _check_pixel_budget(width, height, len(frame_ids) * len(layer_ids))

        images: dict[Path, bytes] = {}
        image_originals: dict[Path, bytes] = {}
        mode = data.get("bboxMode", MASK_MODES["automatic"])
        frame_boxes = []
        for frame_id in frame_ids:
            sources = [path.parent / f"{frame_id}.png"] + [
                path.parent / "layers" / frame_id / f"{layer_id}.png"
                for layer_id in layer_ids
            ]
            for source in sources:
                image_originals[source] = source.read_bytes()
                with Image.open(BytesIO(image_originals[source])) as image:
                    if image.size != (old_width, old_height):
                        raise ValueError(f"Sprite frame has unexpected size: {source}")
                    output = BytesIO()
                    resized = image.resize((width, height), Image.Resampling.NEAREST)
                    if source == sources[0] and mode == MASK_MODES["automatic"]:
                        frame_boxes.append(visible_alpha_box(resized, data.get("collisionTolerance", 0)))
                    resized.save(output, format="PNG")
                    images[source] = output.getvalue()

        metadata_original = data.original
        bom = b"\xef\xbb\xbf" if metadata_original.startswith(b"\xef\xbb\xbf") else b""
        metadata = metadata_original.decode("utf-8-sig")
        numbers = _scaled_sprite_geometry(data, width, height)
        if mode == MASK_MODES["automatic"]:
            bounds = inclusive_mask_bounds(frame_boxes)
            numbers.update({f"bbox_{edge}": value for edge, value in zip(MASK_EDGES, bounds)})
        elif mode == MASK_MODES["full_image"]:
            numbers.update(bbox_left=0, bbox_top=0, bbox_right=width - 1, bbox_bottom=height - 1)
        for key, value in numbers.items():
            pattern = rf'("{key}"\s*:\s*)-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?(?=\s*[,}}])'
            metadata, count = re.subn(pattern, lambda match, value=value: match[1] + str(value),
                                      metadata)
            if count != 1:
                raise ValueError(f"Expected one {key} field in sprite metadata")

        _write_many({**images, path: bom + metadata.encode("utf-8")},
                    {**image_originals, path: metadata_original})
        return {"name": name, "width": width, "height": height,
                "frames": len(frame_ids), "layers": len(layer_ids)}

    def set_object_sprite(self, object_name: str, sprite_name: str | None) -> dict[str, str | None]:
        """Set or clear an object's display sprite."""
        obj, metadata = self._typed_resource_data(object_name, "GMObject")
        sprite = self._typed_resource(sprite_name, "GMSprite") if sprite_name is not None else None
        if metadata.get("spriteId") != sprite:
            metadata["spriteId"] = sprite
            _write_yy(self._inside_project(obj["path"]), metadata)
        return {"object": object_name, "sprite": sprite_name}

    def set_object_collision_sprite(
        self, object_name: str, sprite_name: str | None,
    ) -> dict[str, str | None]:
        obj, metadata = self._typed_resource_data(object_name, "GMObject")
        mask = self._typed_resource(sprite_name, "GMSprite") if sprite_name is not None else None
        if metadata.get("spriteMaskId") != mask:
            metadata["spriteMaskId"] = mask
            _write_yy(self._inside_project(obj["path"]), metadata)
        return {"object": object_name, "collision_sprite": sprite_name}

    def _object_ancestors(self, parent_name: str | None, object_name: str) -> Iterator[tuple[dict, dict]]:
        seen = {object_name}
        while parent_name is not None:
            if parent_name in seen:
                raise ValueError(f"Object inheritance cycle involving {parent_name}")
            seen.add(parent_name)
            ref, metadata = self._typed_resource_data(parent_name, "GMObject")
            yield ref, metadata
            parent = metadata.get("parentObjectId")
            parent_name = parent["name"] if parent else None

    def set_object_parent(self, object_name: str, parent_name: str | None) -> dict[str, Any]:
        obj, metadata = self._typed_resource_data(object_name, "GMObject")
        ancestors = list(self._object_ancestors(parent_name, object_name))
        parent = ancestors[0][0] if ancestors else None
        if parent == metadata.get("parentObjectId"):
            return {"object": object_name, "parent": parent_name}
        inherited = {item["name"] for _, ancestor in ancestors for item in ancestor.get("properties", [])}
        conflicts = inherited.intersection(item["name"] for item in metadata.get("properties", []))
        if conflicts:
            raise ValueError(f"Object already defines inherited variables: {', '.join(sorted(conflicts))}")
        children: dict[str, list[tuple[dict, dict]]] = {}
        for ref in self._resource_references():
            if not isinstance(ref.get("path"), str) or not isinstance(ref.get("name"), str):
                continue
            child = read_yy(self._inside_project(ref["path"]))
            if child.get("resourceType") != "GMObject":
                continue
            child_parent = child.get("parentObjectId")
            if isinstance(child_parent, dict) and isinstance(child_parent.get("path"), str):
                children.setdefault(child_parent["path"], []).append((ref, child))

        definitions = {ref["path"]: {item["name"] for item in ancestor.get("properties", [])}
                       for ref, ancestor in ancestors}
        pending = [(obj, metadata, definitions)]
        visited: set[str] = set()
        while pending:
            ref, current, inherited_definitions = pending.pop()
            if ref["path"] in visited:
                raise ValueError(f"Object inheritance is cyclic or ambiguous at {ref['name']}")
            visited.add(ref["path"])
            for item in current.get("overriddenProperties", []):
                variable = item.get("propertyId")
                if (not isinstance(variable, dict)
                        or not isinstance(variable.get("path"), str)
                        or not isinstance(variable.get("name"), str)
                        or variable["name"] not in inherited_definitions.get(variable["path"], ())):
                    raise ValueError(f"Changing the parent would orphan an inherited variable override on {ref['name']}")
            descendants = children.get(ref["path"], [])
            if descendants:
                available = {**inherited_definitions,
                             ref["path"]: {item["name"] for item in current.get("properties", [])}}
                pending.extend((child_ref, child, available) for child_ref, child in descendants)
        metadata["parentObjectId"] = parent
        _write_yy(self._inside_project(obj["path"]), metadata)
        return {"object": object_name, "parent": parent_name}

    def _object_variable_default(self, kind: str, value: VariableValue) -> str:
        stored = variable_value(kind, value)
        if kind == "asset" and stored != "-1" and self._resource_reference(stored) is None:
            raise ValueError(f"Resource not found: {stored}")
        return stored

    def create_object_variable(
        self, object_name: str, variable_name: str, variable_type: VariableType, value: VariableValue,
    ) -> dict[str, Any]:
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", variable_name):
            raise ValueError("Object variable names must be GML identifiers")
        obj, metadata = self._typed_resource_data(object_name, "GMObject")
        properties = metadata.setdefault("properties", [])
        parent = metadata.get("parentObjectId")
        ancestors = self._object_ancestors(parent["name"] if parent else None, object_name)
        if (any(item["name"] == variable_name for item in properties)
                or any(item["name"] == variable_name for _, ancestor in ancestors
                       for item in ancestor.get("properties", []))):
            raise ValueError(f"Object variable already defined or inherited: {variable_name}")
        stored = self._object_variable_default(variable_type, value)
        properties.append(variable_metadata(variable_name, variable_type, stored))
        _write_yy(self._inside_project(obj["path"]), metadata)
        return {"object": object_name, "variable": variable_name, "type": variable_type, "value": stored}

    def set_object_variable_default(
        self, object_name: str, variable_name: str, value: VariableValue,
    ) -> dict[str, Any]:
        obj, metadata = self._typed_resource_data(object_name, "GMObject")
        variables = [item for item in metadata.get("properties", []) if item["name"] == variable_name]
        if len(variables) != 1:
            raise ValueError(f"Expected one locally defined object variable: {variable_name}")
        variable = variables[0]
        kind = TYPE_NAMES.get(variable.get("varType"))
        if kind is None:
            raise ValueError("This object variable type is not supported")
        stored = self._object_variable_default(kind, value)
        if (kind in {"integer", "real"} and variable.get("rangeEnabled")
                and not variable["rangeMin"] <= value <= variable["rangeMax"]):
            raise ValueError("Default must be within the object's configured variable range")
        variable["value"] = stored
        _write_yy(self._inside_project(obj["path"]), metadata)
        return {"object": object_name, "variable": variable_name, "type": kind, "value": stored}

    def list_object_events(self, object_name: str) -> list[dict[str, Any]]:
        """List an object's events and their source-file status."""
        obj, metadata = self._typed_resource_data(object_name, "GMObject")
        relative_dir = Path(obj["path"]).parent
        result = []
        for event in metadata.get("eventList", []):
            details = event_description(event)
            filename = details.pop("filename")
            source = relative_dir / filename if filename else None
            result.append({**details, "source": source.as_posix() if source else None,
                           "source_exists": self._inside_project(source.as_posix()).is_file()
                           if source else False})
        return result

    def create_object_event(
        self, object_name: str, event_name: str,
        event_number: int | None = None, collision_object: str | None = None,
    ) -> dict[str, Any]:
        """Add one empty object event without overwriting existing code."""
        event_type, event_num, filename = event_spec(event_name, event_number, collision_object)
        obj, metadata = self._typed_resource_data(object_name, "GMObject")
        path = self._inside_project(obj["path"])
        target = self._typed_resource(collision_object, "GMObject") if collision_object else None
        identity = (event_type, event_num, collision_object)
        exists = any(
            event_identity(event) == identity
            for event in metadata.get("eventList", [])
        )
        source = path.parent / filename
        if exists or source.exists():
            raise ValueError(f"Object event already exists: {object_name} {event_name}")
        new_event = _event_metadata(event_type, event_num)
        if target:
            new_event["collisionObjectId"] = target
        metadata.setdefault("eventList", []).append(new_event)
        _write_many({
            source: b"",
            path: _yy_bytes(metadata),
        }, {source: None, path: metadata.original})
        return {"object": object_name, "event": event_name, "event_number": event_num,
                "collision_object": collision_object}

    def set_object_event_code(
        self, object_name: str, event_name: str, code: str,
        event_number: int | None = None, collision_object: str | None = None,
    ) -> dict[str, Any]:
        """Replace code in one existing object event."""
        event_type, event_num, filename = event_spec(event_name, event_number, collision_object)
        obj, metadata = self._typed_resource_data(object_name, "GMObject")
        matches = [event for event in metadata.get("eventList", [])
                   if event_identity(event) == (event_type, event_num, collision_object)]
        source = self._inside_project(obj["path"]).parent / filename
        if len(matches) != 1:
            raise ValueError(f"Object event not found or ambiguous: {object_name} {event_name}")
        if matches[0].get("isDnD"):
            raise ValueError(f"Cannot replace GML Visual event code: {object_name} {event_name}")
        _write_gml(source, code)
        return {"object": object_name, "event": event_name, "event_number": event_num,
                "collision_object": collision_object}

    def remove_object_event(
        self, object_name: str, event_name: str,
        event_number: int | None = None, collision_object: str | None = None,
    ) -> dict[str, Any]:
        """Remove one event's metadata and source file."""
        event_type, event_num, filename = event_spec(event_name, event_number, collision_object)
        obj, metadata = self._typed_resource_data(object_name, "GMObject")
        path = self._inside_project(obj["path"])
        source = path.parent / filename
        matches = [event for event in metadata.get("eventList", [])
                   if event_identity(event) == (event_type, event_num, collision_object)]
        if len(matches) != 1:
            raise ValueError(f"Object event not found or ambiguous: {object_name} {event_name}")
        try:
            source_original = source.read_bytes()
        except FileNotFoundError:
            source_original = None
        metadata["eventList"] = [event for event in metadata.get("eventList", [])
                                 if event_identity(event) != (event_type, event_num,
                                                              collision_object)]
        _write_many({path: _yy_bytes(metadata), source: None},
                    {path: metadata.original, source: source_original})
        return {"object": object_name, "event": event_name, "event_number": event_num,
                "collision_object": collision_object}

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
        return _room_layer(room, layer_name, "GMRBackgroundLayer")[1]

    def list_room_layers(self, room_name: str) -> list[dict[str, Any]]:
        """List room layers, including nested layers and their parent names."""
        _, room = self._room(room_name)
        return [
            {"name": layer["name"], "type": layer["resourceType"],
             "depth": layer.get("depth"), "visible": layer.get("visible"), "parent": parent}
            for _, layer, parent in _room_layers(room.get("layers", []))
        ]

    def inspect_tileset(self, name: str) -> dict[str, Any]:
        """Inspect a tile set's source sprite and cell geometry."""
        reference, data = self._typed_resource_data(name, "GMTileSet")
        sprite = data.get("spriteId")
        if not isinstance(sprite, dict) or not isinstance(sprite.get("name"), str):
            raise ValueError(f"Tile set has no source sprite: {name}")
        source = self._typed_resource(sprite["name"], "GMSprite")
        if source["path"] != sprite.get("path"):
            raise ValueError(f"Tile set sprite path mismatch: {name}")
        return {"name": name, "path": reference["path"], "sprite": sprite["name"],
                "tile_width": data.get("tileWidth"), "tile_height": data.get("tileHeight"),
                "columns": data.get("out_columns"), "tile_count": data.get("tile_count"),
                "x_offset": data.get("tilexoff"), "y_offset": data.get("tileyoff"),
                "horizontal_separation": data.get("tilehsep"),
                "vertical_separation": data.get("tilevsep")}

    def create_tileset(
        self, name: str, sprite_name: str, tile_width: int, tile_height: int,
    ) -> dict[str, Any]:
        """Create a plain tileset from a grid-aligned sprite."""
        sprite, source = self._typed_resource_data(sprite_name, "GMSprite")
        if len(source.get("frames", [])) != 1:
            raise ValueError("Tile set source sprite must have exactly one frame")
        metadata = tileset_metadata(name, sprite_name, sprite["path"],
                                    source["width"], source["height"],
                                    tile_width, tile_height)
        metadata["textureGroupId"] = source.get("textureGroupId", metadata["textureGroupId"])
        directory = self._new_resource_directory(name, "tilesets")
        relative = f"tilesets/{name}/{name}.yy"
        with _creating_directory(directory):
            _write_yy(directory / f"{name}.yy", metadata)
            _append_yy_array(self.file, "resources", {"id": {"name": name, "path": relative}})
        return {"name": name, "path": relative, "sprite": sprite_name,
                "columns": metadata["out_columns"], "tile_count": metadata["tile_count"]}

    def create_tile_layer(
        self, room_name: str, layer_name: str, tileset_name: str,
        depth: int, width: int, height: int, parent_layer: str | None = None,
    ) -> dict[str, Any]:
        """Create an empty tile map layer with explicit dimensions in cells."""
        if (type(width) is not int or type(height) is not int or width <= 0 or height <= 0
                or width * height > MAX_TILE_CELLS):
            raise ValueError("Tile map must contain between 1 and 262144 cells")
        tileset = self._typed_resource(tileset_name, "GMTileSet")
        path, room = self._room(room_name)
        container = _new_room_layer_container(room, layer_name, depth, parent_layer)
        layer = {
            "$GMRTileLayer": "", "%Name": layer_name,
            "depth": depth, "effectEnabled": True, "effectType": None,
            "gridX": 32, "gridY": 32, "hierarchyFrozen": False,
            "inheritLayerDepth": False, "inheritLayerSettings": False,
            "inheritSubLayers": True, "inheritVisibility": True,
            "layers": [], "name": layer_name, "properties": [],
            "resourceType": "GMRTileLayer", "resourceVersion": "2.0",
            "tiles": encode_tiles(width, height, [0] * (width * height)),
            "tilesetId": {"name": tileset_name, "path": tileset["path"]},
            "userdefinedDepth": True, "visible": True,
            "x": 0, "y": 0,
        }
        container.append(layer)
        _write_yy(path, room)
        return {"room": room_name, "layer": layer_name,
                "tileset": tileset_name, "width": width, "height": height,
                "parent": parent_layer}

    def read_tile_region(
        self, room_name: str, layer_name: str, x: int, y: int, width: int, height: int,
    ) -> dict[str, Any]:
        """Read a bounded rectangle of raw tile data values."""
        _, room = self._room(room_name)
        layer, columns, rows, cells = _tile_layer(room, layer_name)
        tile_region_bounds(x, y, width, height, columns, rows)
        values = [cells[(y + row) * columns + x:(y + row) * columns + x + width]
                  for row in range(height)]
        return {"room": room_name, "layer": layer_name,
                "tileset": _tile_set_name(layer), "x": x, "y": y,
                "width": width, "height": height, "values": values}

    def preview_tile_region(
        self, room_name: str, layer_name: str, x: int, y: int,
        values: list[list[int]],
    ) -> dict[str, Any]:
        """Preview exact cell changes and return a revision for that edit."""
        _, room = self._room(room_name)
        _, _, _, _, tileset_name, changes, revision = self._prepare_tile_edit(
            room, layer_name, x, y, values,
        )
        return {"room": room_name, "layer": layer_name, "tileset": tileset_name,
                "changes": changes, "revision": revision}

    def _prepare_tile_edit(
        self, room: dict, layer_name: str, x: int, y: int, values: list[list[int]],
    ) -> tuple[dict, int, int, list[int], str, list[dict[str, int]], str]:
        layer, columns, rows, cells = _tile_layer(room, layer_name)
        tile_rectangle(x, y, values, columns, rows)
        tileset_name = _tile_set_name(layer)
        reference, tileset = self._typed_resource_data(tileset_name, "GMTileSet")
        if layer["tilesetId"].get("path") != reference["path"]:
            raise ValueError(f"Tile layer {layer_name} has a tileset path mismatch for {tileset_name}")
        check_tile_indices((value for row in values for value in row), tileset.get("tile_count"))
        changes = []
        for row_index, row in enumerate(values):
            for column_index, value in enumerate(row):
                cell_x, cell_y = x + column_index, y + row_index
                before = cells[cell_y * columns + cell_x]
                if before != value:
                    changes.append({"x": cell_x, "y": cell_y,
                                    "before": before, "after": value})
        revision = _revision(
            {room.path: room.original, tileset.path: tileset.original},
            self.root, edit=["tiles", layer_name, x, y, values],
        )
        return layer, columns, rows, cells, tileset_name, changes, revision

    def write_tile_region(
        self, room_name: str, layer_name: str, x: int, y: int,
        values: list[list[int]], expected_revision: str,
    ) -> dict[str, Any]:
        """Apply a previewed rectangle if the room, tileset and edit still match."""
        path, room = self._room(room_name)
        layer, columns, rows, cells, _, changes, revision = self._prepare_tile_edit(
            room, layer_name, x, y, values,
        )
        if revision != expected_revision:
            raise ValueError("Room, tileset or requested tile edit changed since the preview; preview again")
        if not changes:
            return {"room": room_name, "layer": layer_name, "changed": 0}
        for row_index, row in enumerate(values):
            start = (y + row_index) * columns + x
            cells[start:start + len(row)] = row
        layer["tiles"] = encode_tiles(columns, rows, cells)
        _write_yy(path, room)
        return {"room": room_name, "layer": layer_name,
                "changed": len(changes)}

    def create_room_layer(
        self, room_name: str, layer_name: str, layer_type: str,
        depth: int, parent_layer: str | None = None,
    ) -> dict[str, Any]:
        """Create one empty instance, background, or asset layer, optionally nested."""
        kinds = {"instance": "GMRInstanceLayer", "background": "GMRBackgroundLayer",
                 "asset": "GMRAssetLayer"}
        if layer_type not in kinds:
            raise ValueError("Layer type must be instance, background, or asset")
        path, room = self._room(room_name)
        container = _new_room_layer_container(room, layer_name, depth, parent_layer)
        kind = kinds[layer_type]
        layer = {
            f"${kind}": "", "%Name": layer_name, "depth": depth,
            "effectEnabled": True, "effectType": None, "gridX": 32, "gridY": 32,
            "hierarchyFrozen": False, "inheritLayerDepth": False,
            "inheritLayerSettings": False, "inheritSubLayers": True,
            "inheritVisibility": True, "layers": [], "name": layer_name,
            "properties": [], "resourceType": kind, "resourceVersion": "2.0",
            "userdefinedDepth": True, "visible": True,
        }
        if layer_type == "instance":
            layer["instances"] = []
        elif layer_type == "asset":
            layer["assets"] = []
        else:
            layer.update({
                "animationFPS": 15.0, "animationSpeedType": 0,
                "colour": 4294967295, "hspeed": 0.0, "htiled": False,
                "spriteId": None, "stretch": False, "userdefinedAnimFPS": False,
                "vspeed": 0.0, "vtiled": False, "x": 0, "y": 0,
            })
        container.append(layer)
        _write_yy(path, room)
        return {"room": room_name, "layer": layer_name, "type": layer_type,
                "depth": depth, "parent": parent_layer}

    def delete_empty_room_layer(self, room_name: str, layer_name: str) -> dict[str, str]:
        """Delete a layer only when it has no content or child layers."""
        path, room = self._room(room_name)
        container, layer = _room_layer(room, layer_name)
        tiles = layer.get("tiles")
        if tiles is not None and any(decode_tiles(tiles)[2]):
            raise ValueError(f"Room layer is not empty: {layer_name}")
        if (layer.get("layers") or layer.get("instances") or layer.get("spriteId")
                or layer.get("assets") or layer.get("properties")):
            raise ValueError(f"Room layer is not empty: {layer_name}")
        if layer.get("resourceType") not in {
            "GMRInstanceLayer", "GMRBackgroundLayer", "GMRAssetLayer", "GMRTileLayer",
        }:
            raise ValueError(f"Unsupported room layer type: {layer_name}")
        container.remove(layer)
        _write_yy(path, room)
        return {"room": room_name, "layer": layer_name}

    def set_room_layer_depth(self, room_name: str, layer_name: str, depth: int) -> dict[str, Any]:
        """Set the drawing depth of one room layer."""
        if type(depth) is not int or not -16000 <= depth <= 16000:
            raise ValueError("Layer depth must be an integer from -16000 to 16000")
        path, room = self._room(room_name)
        layer = _room_layer(room, layer_name)[1]
        layer["depth"] = depth
        layer["userdefinedDepth"] = True
        _write_yy(path, room)
        return {"room": room_name, "layer": layer_name, "depth": depth}

    def set_room_layer_visibility(self, room_name: str, layer_name: str, visible: bool) -> dict[str, Any]:
        """Set the visibility of one room layer."""
        if type(visible) is not bool:
            raise ValueError("Visible must be a boolean")
        path, room = self._room(room_name)
        layer = _room_layer(room, layer_name)[1]
        layer["visible"] = visible
        _write_yy(path, room)
        return {"room": room_name, "layer": layer_name, "visible": visible}

    def set_room_background(
        self, room_name: str, layer_name: str, sprite_name: str | None,
    ) -> dict[str, str | None]:
        """Set or clear a background sprite while preserving layer settings."""
        sprite = self._typed_resource(sprite_name, "GMSprite") if sprite_name is not None else None
        path, room = self._room(room_name)
        layer = self._background_layer(room, layer_name)
        if layer.get("spriteId") != sprite:
            layer["spriteId"] = sprite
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
        """Copy room settings and layer structure without creation code or placed assets."""
        path = self._new_resource_directory(name, "rooms")
        _, template = self._room(template_room_name)
        if template.get("parentRoom") is not None:
            raise ValueError("Inherited rooms cannot be used as templates")
        for _, layer, _ in _room_layers(template.get("layers", [])):
            if layer.get("resourceType") not in {
                "GMRInstanceLayer", "GMRBackgroundLayer", "GMRAssetLayer", "GMRTileLayer",
            }:
                raise ValueError("Template room contains an unsupported layer type")
        template["creationCodeFile"] = ""
        template["instanceCreationOrder"] = []
        for _, layer, _ in _room_layers(template["layers"]):
            if layer["resourceType"] == "GMRInstanceLayer":
                layer["instances"] = []
            elif layer["resourceType"] == "GMRAssetLayer":
                layer["assets"] = []
            elif layer["resourceType"] == "GMRTileLayer":
                width, height, _ = decode_tiles(layer["tiles"])
                layer["tiles"] = encode_tiles(width, height, [0] * (width * height))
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
        matches = [(container, node, parents)
                   for container, node, _, parents in _room_order_entries(
                       project.get("RoomOrderNodes", []))
                   if isinstance(node.get("roomId"), dict)
                   and node["roomId"].get("name") == room_name]
        if len(matches) != 1:
            raise ValueError(f"Room order entry not found or ambiguous: {room_name}")
        container, node, parents = matches[0]
        container.remove(node)
        container.insert(0, node)
        for parent_container, group in reversed(parents):
            parent_container.remove(group)
            parent_container.insert(0, group)
        _write_yy(self.file, project)
        return {"room": room_name}

    def get_room_camera_settings(self, room_name: str) -> dict[str, Any]:
        """Inspect room dimensions, viewport flags, and the eight camera views."""
        _, room = self._room(room_name)
        settings = room.get("roomSettings", {})
        return {
            "room": room_name, "width": settings.get("Width"),
            "height": settings.get("Height"),
            "inheritRoomSettings": settings.get("inheritRoomSettings", False),
            "viewSettings": room.get("viewSettings", {}),
            "views": room.get("views", []),
        }

    def _set_room_view_fields(
        self, room_name: str, view_index: int, fields: dict[str, Any],
    ) -> None:
        path, room = self._room(room_name)
        _room_view(room, view_index).update(fields)
        _write_yy(path, room)

    def set_room_size(self, room_name: str, width: int, height: int) -> dict[str, Any]:
        """Set room dimensions without changing cameras or viewport sizes."""
        _room_rectangle(0, 0, width, height)
        path, room = self._room(room_name)
        settings = room.get("roomSettings")
        if not isinstance(settings, dict) or settings.get("inheritRoomSettings"):
            raise ValueError("Room settings are missing or inherited")
        settings["Width"], settings["Height"] = width, height
        _write_yy(path, room)
        return {"room": room_name, "width": width, "height": height}

    def set_room_viewports_enabled(self, room_name: str, enabled: bool) -> dict[str, Any]:
        """Enable or disable the room's viewport system."""
        if type(enabled) is not bool:
            raise ValueError("Enabled must be a boolean")
        path, room = self._room(room_name)
        settings = _room_view_settings(room)
        settings["enableViews"] = enabled
        _write_yy(path, room)
        return {"room": room_name, "enabled": enabled}

    def set_room_viewport_background_clear(
        self, room_name: str, clear: bool,
    ) -> dict[str, Any]:
        """Set whether viewports clear transparent areas before drawing."""
        if type(clear) is not bool:
            raise ValueError("Clear must be a boolean")
        path, room = self._room(room_name)
        settings = _room_view_settings(room)
        settings["clearViewBackground"] = clear
        _write_yy(path, room)
        return {"room": room_name, "clear": clear}

    def set_room_display_buffer_clear(self, room_name: str, clear: bool) -> dict[str, Any]:
        """Set whether empty window areas are cleared each frame."""
        if type(clear) is not bool:
            raise ValueError("Clear must be a boolean")
        path, room = self._room(room_name)
        settings = _room_view_settings(room)
        settings["clearDisplayBuffer"] = clear
        _write_yy(path, room)
        return {"room": room_name, "clear": clear}

    def set_room_viewport_visibility(
        self, room_name: str, view_index: int, visible: bool,
    ) -> dict[str, Any]:
        """Set one room viewport's visibility."""
        if type(visible) is not bool:
            raise ValueError("Visible must be a boolean")
        self._set_room_view_fields(room_name, view_index, {"visible": visible})
        return {"room": room_name, "view_index": view_index, "visible": visible}

    def set_room_camera_view(
        self, room_name: str, view_index: int,
        x: int, y: int, width: int, height: int,
    ) -> dict[str, Any]:
        """Set the room rectangle seen by one camera view."""
        _room_rectangle(x, y, width, height)
        self._set_room_view_fields(room_name, view_index,
                                   {"xview": x, "yview": y, "wview": width, "hview": height})
        return {"room": room_name, "view_index": view_index,
                "x": x, "y": y, "width": width, "height": height}

    def set_room_viewport_rect(
        self, room_name: str, view_index: int,
        x: int, y: int, width: int, height: int,
    ) -> dict[str, Any]:
        """Set where one camera view is displayed in the window."""
        _room_rectangle(x, y, width, height)
        self._set_room_view_fields(room_name, view_index,
                                   {"xport": x, "yport": y, "wport": width, "hport": height})
        return {"room": room_name, "view_index": view_index,
                "x": x, "y": y, "width": width, "height": height}

    def set_room_camera_follow_target(
        self, room_name: str, view_index: int, object_name: str | None,
    ) -> dict[str, Any]:
        """Choose or clear the object followed by one camera view."""
        if object_name == "":
            raise ValueError("Object name must be nonempty or null to clear")
        obj = self._typed_resource(object_name, "GMObject") if object_name else None
        reference = {"name": object_name, "path": obj["path"]} if obj else None
        self._set_room_view_fields(room_name, view_index, {"objectId": reference})
        return {"room": room_name, "view_index": view_index, "object": object_name}

    def set_room_camera_follow_settings(
        self, room_name: str, view_index: int,
        horizontal_border: int | None = None, vertical_border: int | None = None,
        horizontal_speed: float | None = None, vertical_speed: float | None = None,
    ) -> dict[str, Any]:
        """Change only the supplied follow borders or speeds of one camera view."""
        fields = {
            "hborder": horizontal_border, "vborder": vertical_border,
            "hspeed": horizontal_speed, "vspeed": vertical_speed,
        }
        changes = {key: value for key, value in fields.items() if value is not None}
        if not changes:
            raise ValueError("Specify at least one follow setting")
        for key in ("hborder", "vborder"):
            if key in changes and (type(changes[key]) is not int or changes[key] < 0):
                raise ValueError(f"{key} must be a nonnegative integer")
        for key in ("hspeed", "vspeed"):
            if key in changes and (speed := _finite_number(changes[key], key)) != -1 and speed < 0:
                raise ValueError(f"{key} must be -1 or nonnegative")
        self._set_room_view_fields(room_name, view_index, changes)
        return {"room": room_name, "view_index": view_index, **changes}

    def list_instances(self, room_name: str) -> list[dict[str, Any]]:
        """List instances on all instance layers of a room."""
        _, room = self._room(room_name)
        return [
            {"name": instance["name"], "object": instance["objectId"]["name"],
             "x": instance["x"], "y": instance["y"], "layer": layer["name"],
             "scaleX": instance.get("scaleX", 1.0), "scaleY": instance.get("scaleY", 1.0),
             "rotation": instance.get("rotation", 0.0)}
            for _, layer, _ in _room_layers(room.get("layers", []))
            if layer.get("resourceType") == "GMRInstanceLayer"
            for instance in layer.get("instances", [])
        ]

    def _room_code_path(self, room_path: Path, filename: str) -> Path:
        source = room_path.parent / filename
        if source.resolve() != source:
            raise ValueError(f"Creation code path must be a regular file in the room: {filename}")
        return source

    def _write_room_code(
        self, path: Path, room: dict, source: Path, code: str | None, already_linked: bool,
    ) -> None:
        try:
            original = source.read_bytes()
        except FileNotFoundError:
            original = None
        if not already_linked and original is not None:
            raise ValueError(f"Unlinked creation code file already exists: {source.name}")
        changes: dict[Path, bytes | None] = {path: _yy_bytes(room)}
        expected: dict[Path, bytes | None] = {path: room.original}
        if code is not None:
            bom = b"\xef\xbb\xbf" if original and original.startswith(b"\xef\xbb\xbf") else b""
            changes = {source: bom + code.encode("utf-8"), **changes}
            expected[source] = original
        elif already_linked and original is not None:
            changes[source] = None
            expected[source] = original
        _write_many(changes, expected)

    def set_room_creation_code(self, room_name: str, code: str | None) -> dict[str, Any]:
        path, room = self._room(room_name)
        if room.get("inheritCode") or room.get("isDnd"):
            raise ValueError("Cannot edit inherited or GML Visual room creation code")
        source = self._room_code_path(path, "RoomCreationCode.gml")
        relative = source.relative_to(self.root).as_posix()
        reference = "${project_dir}/" + relative
        current = room.get("creationCodeFile", "")
        if current and current not in (reference, relative):
            raise ValueError("Room creation code uses an unsupported file path")
        room["creationCodeFile"] = (current or reference) if code is not None else ""
        self._write_room_code(path, room, source, code, bool(current))
        return {"room": room_name, "path": relative if code is not None else None}

    def set_instance_creation_code(
        self, room_name: str, instance_name: str, code: str | None,
    ) -> dict[str, Any]:
        path, room = self._room(room_name)
        _, instance = _room_instance(room, instance_name)
        if instance.get("inheritCode") or instance.get("isDnd"):
            raise ValueError("Cannot edit inherited or GML Visual instance creation code")
        _resource_name(instance_name)
        source = self._room_code_path(path, f"InstanceCreationCode_{instance_name}.gml")
        already_linked = bool(instance.get("hasCreationCode"))
        instance["hasCreationCode"] = code is not None
        self._write_room_code(path, room, source, code, already_linked)
        return {"room": room_name, "name": instance_name,
                "path": source.relative_to(self.root).as_posix() if code is not None else None}

    def move_instance_in_creation_order(
        self, room_name: str, instance_name: str, anchor_name: str,
        position: Literal["before", "after"],
    ) -> dict[str, Any]:
        path, room = self._room(room_name)
        _require_local_creation_order(room)
        if instance_name == anchor_name or position not in ("before", "after"):
            raise ValueError("Choose before or after a different instance")
        _room_instance(room, instance_name)
        _room_instance(room, anchor_name)
        order = room.get("instanceCreationOrder")
        if not isinstance(order, list) or any(
            not isinstance(entry, dict) or not isinstance(entry.get("name"), str) for entry in order
        ):
            raise ValueError("Invalid instance creation order")
        names = [entry["name"] for entry in order]
        if len(set(names)) != len(names) or instance_name not in names or anchor_name not in names:
            raise ValueError("Creation order has duplicate or missing entries")
        old_index = names.index(instance_name)
        entry = order.pop(old_index)
        names.pop(old_index)
        index = names.index(anchor_name) + (position == "after")
        order.insert(index, entry)
        if index != old_index:
            _write_yy(path, room)
        return {"room": room_name, "name": instance_name, "index": index}

    def _set_room_element_fields(
        self, room_name: str, name: str,
        find: Callable[[dict, str], tuple[dict, dict]], fields: dict[str, Any],
    ) -> None:
        path, room = self._room(room_name)
        _, element = find(room, name)
        element.update(fields)
        _write_yy(path, room)

    def place_instance(
        self, room_name: str, object_name: str, layer_name: str,
        x: float, y: float,
    ) -> dict[str, Any]:
        """Place an existing object on an instance layer."""
        _finite_number(x, "x")
        _finite_number(y, "y")
        obj = self._typed_resource(object_name, "GMObject")
        path, room = self._room(room_name)
        _require_local_creation_order(room)
        layer = _room_layer(room, layer_name, "GMRInstanceLayer")[1]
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
        layer.setdefault("instances", []).append(instance)
        room.setdefault("instanceCreationOrder", []).append({
            "name": name, "path": path.relative_to(self.root).as_posix(),
        })
        _write_yy(path, room)
        return {"name": name, "object": object_name, "room": room_name, "layer": layer_name, "x": x, "y": y}

    def move_instance(self, room_name: str, instance_name: str, x: float, y: float) -> dict[str, Any]:
        """Move a room instance to new coordinates."""
        _finite_number(x, "x")
        _finite_number(y, "y")
        self._set_room_element_fields(room_name, instance_name, _room_instance,
                                      {"x": x, "y": y})
        return {"name": instance_name, "room": room_name, "x": x, "y": y}

    def set_instance_scale(
        self, room_name: str, instance_name: str, scale_x: float, scale_y: float,
    ) -> dict[str, Any]:
        """Set both scale axes of one room instance."""
        _finite_number(scale_x, "scale_x")
        _finite_number(scale_y, "scale_y")
        self._set_room_element_fields(room_name, instance_name, _room_instance,
                                      {"scaleX": scale_x, "scaleY": scale_y})
        return {"room": room_name, "name": instance_name,
                "scaleX": scale_x, "scaleY": scale_y}

    def set_instance_rotation(
        self, room_name: str, instance_name: str, rotation: float,
    ) -> dict[str, Any]:
        """Set the rotation in degrees of one room instance."""
        _finite_number(rotation, "rotation")
        self._set_room_element_fields(room_name, instance_name, _room_instance,
                                      {"rotation": rotation})
        return {"room": room_name, "name": instance_name, "rotation": rotation}

    def move_instance_to_layer(
        self, room_name: str, instance_name: str, layer_name: str,
    ) -> dict[str, str]:
        """Move one room instance to another instance layer."""
        path, room = self._room(room_name)
        source, instance = _room_instance(room, instance_name)
        target = _room_layer(room, layer_name, "GMRInstanceLayer")[1]
        if source is not target:
            source["instances"].remove(instance)
            target.setdefault("instances", []).append(instance)
            _write_yy(path, room)
        return {"room": room_name, "name": instance_name, "layer": layer_name}

    def remove_instance(self, room_name: str, instance_name: str) -> dict[str, str]:
        """Remove one room instance and its creation-order entry."""
        path, room = self._room(room_name)
        _require_local_creation_order(room)
        layer, instance = _room_instance(room, instance_name)
        order = room.get("instanceCreationOrder", [])
        matches = [entry for entry in order if entry.get("name") == instance_name]
        if len(matches) != 1:
            raise ValueError(f"Instance creation-order entry not found or ambiguous: {instance_name}")
        layer["instances"].remove(instance)
        order.remove(matches[0])
        if instance.get("hasCreationCode") and not instance.get("inheritCode"):
            _resource_name(instance_name)
            source = self._room_code_path(path, f"InstanceCreationCode_{instance_name}.gml")
            self._write_room_code(path, room, source, None, True)
        else:
            _write_yy(path, room)
        return {"room": room_name, "name": instance_name}

    def list_sprite_elements(self, room_name: str) -> list[dict[str, Any]]:
        """List sprite graphics placed on the room's asset layers."""
        _, room = self._room(room_name)
        return [
            {"name": asset["name"], "sprite": asset["spriteId"]["name"],
             "layer": layer["name"], "x": asset["x"], "y": asset["y"],
             "scaleX": asset.get("scaleX", 1.0), "scaleY": asset.get("scaleY", 1.0),
             "rotation": asset.get("rotation", 0.0)}
            for _, layer, _ in _room_layers(room.get("layers", []))
            if layer.get("resourceType") == "GMRAssetLayer"
            for asset in layer.get("assets", [])
            if asset.get("resourceType") == "GMRSpriteGraphic"
        ]

    def place_sprite_element(
        self, room_name: str, sprite_name: str, layer_name: str, x: float, y: float,
    ) -> dict[str, Any]:
        """Place an existing sprite on an asset layer without creating an object."""
        _finite_number(x, "x")
        _finite_number(y, "y")
        sprite = self._typed_resource(sprite_name, "GMSprite")
        path, room = self._room(room_name)
        layer = _room_layer(room, layer_name, "GMRAssetLayer")[1]
        name = f"graphic_{uuid.uuid4().hex.upper()}"
        element = {
            "$GMRSpriteGraphic": "v1", "%Name": name,
            "animationSpeed": 1.0, "colour": 4294967295, "frozen": False,
            "headPosition": 0.0, "ignore": False, "inheritedItemId": None,
            "inheritItemSettings": False, "name": name,
            "resourceType": "GMRSpriteGraphic", "resourceVersion": "2.0",
            "rotation": 0.0, "scaleX": 1.0, "scaleY": 1.0,
            "spriteId": {"name": sprite_name, "path": sprite["path"]},
            "x": x, "y": y,
        }
        layer.setdefault("assets", []).append(element)
        _write_yy(path, room)
        return {"room": room_name, "name": name, "sprite": sprite_name,
                "layer": layer_name, "x": x, "y": y}

    def move_sprite_element(
        self, room_name: str, element_name: str, x: float, y: float,
    ) -> dict[str, Any]:
        """Move one placed sprite to new room coordinates."""
        _finite_number(x, "x")
        _finite_number(y, "y")
        self._set_room_element_fields(room_name, element_name, _room_sprite_element,
                                      {"x": x, "y": y})
        return {"room": room_name, "name": element_name, "x": x, "y": y}

    def set_sprite_element_scale(
        self, room_name: str, element_name: str, scale_x: float, scale_y: float,
    ) -> dict[str, Any]:
        """Set both scale axes of one placed sprite."""
        _finite_number(scale_x, "scale_x")
        _finite_number(scale_y, "scale_y")
        self._set_room_element_fields(room_name, element_name, _room_sprite_element,
                                      {"scaleX": scale_x, "scaleY": scale_y})
        return {"room": room_name, "name": element_name,
                "scaleX": scale_x, "scaleY": scale_y}

    def set_sprite_element_rotation(
        self, room_name: str, element_name: str, rotation: float,
    ) -> dict[str, Any]:
        """Set the rotation in degrees of one placed sprite."""
        _finite_number(rotation, "rotation")
        self._set_room_element_fields(room_name, element_name, _room_sprite_element,
                                      {"rotation": rotation})
        return {"room": room_name, "name": element_name, "rotation": rotation}

    def move_sprite_element_to_layer(
        self, room_name: str, element_name: str, layer_name: str,
    ) -> dict[str, str]:
        """Move one sprite graphic to another asset layer."""
        path, room = self._room(room_name)
        source, element = _room_sprite_element(room, element_name)
        target = _room_layer(room, layer_name, "GMRAssetLayer")[1]
        if source is not target:
            source["assets"].remove(element)
            target.setdefault("assets", []).append(element)
            _write_yy(path, room)
        return {"room": room_name, "name": element_name, "layer": layer_name}

    def remove_sprite_element(self, room_name: str, element_name: str) -> dict[str, str]:
        """Remove one placed sprite without deleting the sprite resource."""
        path, room = self._room(room_name)
        layer, element = _room_sprite_element(room, element_name)
        layer["assets"].remove(element)
        _write_yy(path, room)
        return {"room": room_name, "name": element_name}
