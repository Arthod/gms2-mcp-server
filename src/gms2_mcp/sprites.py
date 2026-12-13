"""GameMaker sprite metadata for PNG frame imports."""

from __future__ import annotations

import re
import struct
import uuid
from collections.abc import Iterable
from io import BytesIO
from pathlib import Path
from typing import Any, Literal

from PIL import Image

from .metadata import _atomic_write, _check_unchanged

_MAX_DECODED_PIXELS = 32_000_000
MaskShape = Literal["precise", "rectangle", "ellipse", "diamond", "precise_per_frame", "rotated_rectangle"]
MaskMode = Literal["automatic", "full_image", "manual"]
MASK_SHAPES = {"precise": 0, "rectangle": 1, "ellipse": 2, "diamond": 3,
               "precise_per_frame": 4, "rotated_rectangle": 5}
MASK_MODES = {"automatic": 0, "full_image": 1, "manual": 2}
MASK_EDGES = ("left", "top", "right", "bottom")


def visible_alpha_box(image: Image.Image, tolerance: int) -> tuple[int, int, int, int] | None:
    alpha = image.convert("RGBA").getchannel("A")
    return alpha.point([255 if level > tolerance else 0 for level in range(256)]).getbbox()


def inclusive_mask_bounds(boxes: Iterable[tuple[int, int, int, int] | None]) -> list[int]:
    bounds = [box for box in boxes if box is not None]
    if not bounds:
        return [0, 0, 0, 0]
    return [min(box[0] for box in bounds), min(box[1] for box in bounds),
            max(box[2] for box in bounds) - 1, max(box[3] for box in bounds) - 1]


def automatic_mask_bounds(directory: Path, data: dict[str, Any], tolerance: int) -> list[int]:
    width, height = data["width"], data["height"]
    frames = data.get("frames", [])
    _check_pixel_budget(width, height, len(frames))
    bounds = []
    for frame in frames:
        frame_id = frame.get("name", "")
        if not isinstance(frame_id, str) or not re.fullmatch(r"[0-9a-fA-F-]{36}", frame_id):
            raise ValueError("Sprite contains an invalid frame identifier")
        with Image.open(directory / f"{frame_id}.png") as image:
            if image.size != (width, height):
                raise ValueError(f"Sprite frame has unexpected size: {frame_id}")
            bounds.append(visible_alpha_box(image, tolerance))
    return inclusive_mask_bounds(bounds)


def _check_pixel_budget(width: int, height: int, frames: int) -> None:
    if width * height * frames > _MAX_DECODED_PIXELS:
        raise ValueError("Sprite frames exceed the 32 million decoded pixel limit")


def png_size(path: Path) -> tuple[int, int]:
    with path.open("rb") as image:
        header = image.read(24)
    if len(header) < 24 or header[:8] != b"\x89PNG\r\n\x1a\n" or header[12:16] != b"IHDR":
        raise ValueError(f"Expected a PNG image: {path}")
    width, height = struct.unpack(">II", header[16:24])
    if not 0 < width <= 4096 or not 0 < height <= 4096:
        raise ValueError(f"Unsupported PNG dimensions: {width}x{height}")
    return width, height


def sprite_metadata(name: str, width: int, height: int, frame_ids: list[str], fps: float) -> dict[str, Any]:
    """Build a centered, single-layer GameMaker sprite with a frame sequence."""
    layer_id = str(uuid.uuid4())
    resource_path = f"sprites/{name}/{name}.yy"
    keyframes = [
        {
            "$Keyframe<SpriteFrameKeyframe>": "",
            "Channels": {"0": {
                "$SpriteFrameKeyframe": "",
                "Id": {"name": frame_id, "path": resource_path},
                "resourceType": "SpriteFrameKeyframe", "resourceVersion": "2.0",
            }},
            "Disabled": False, "id": str(uuid.uuid4()), "IsCreationKey": False,
            "Key": float(index), "Length": 1.0,
            "resourceType": "Keyframe<SpriteFrameKeyframe>",
            "resourceVersion": "2.0", "Stretch": False,
        }
        for index, frame_id in enumerate(frame_ids)
    ]
    empty_events = {
        "$KeyframeStore<MessageEventKeyframe>": "", "Keyframes": [],
        "resourceType": "KeyframeStore<MessageEventKeyframe>", "resourceVersion": "2.0",
    }
    empty_moments = {
        "$KeyframeStore<MomentsEventKeyframe>": "", "Keyframes": [],
        "resourceType": "KeyframeStore<MomentsEventKeyframe>", "resourceVersion": "2.0",
    }
    sequence = {
        "$GMSequence": "v1", "%Name": name, "autoRecord": True,
        "backdropHeight": height, "backdropImageOpacity": 0.5,
        "backdropImagePath": "", "backdropWidth": width,
        "backdropXOffset": 0.0, "backdropYOffset": 0.0,
        "events": empty_events, "eventStubScript": None,
        "eventToFunction": {}, "length": float(len(frame_ids)),
        "lockOrigin": False, "moments": empty_moments, "name": name,
        "playback": 1, "playbackSpeed": fps, "playbackSpeedType": 0,
        "resourceType": "GMSequence", "resourceVersion": "2.0",
        "seqHeight": float(height), "seqWidth": float(width),
        "showBackdrop": True, "showBackdropImage": False,
        "timeUnits": 1,
        "tracks": [{
            "$GMSpriteFramesTrack": "", "builtinName": 0, "events": [],
            "inheritsTrackColour": True, "interpolation": 1,
            "isCreationTrack": False,
            "keyframes": {
                "$KeyframeStore<SpriteFrameKeyframe>": "", "Keyframes": keyframes,
                "resourceType": "KeyframeStore<SpriteFrameKeyframe>",
                "resourceVersion": "2.0",
            },
            "modifiers": [], "name": "frames",
            "resourceType": "GMSpriteFramesTrack", "resourceVersion": "2.0",
            "spriteId": None, "trackColour": 0, "tracks": [], "traits": 0,
        }],
        "visibleRange": None, "volume": 1.0,
        "xorigin": width // 2, "yorigin": height // 2,
    }
    return {
        "$GMSprite": "", "%Name": name, "bboxMode": 0,
        "bbox_bottom": height - 1, "bbox_left": 0,
        "bbox_right": width - 1, "bbox_top": 0,
        "collisionKind": 1, "collisionTolerance": 0,
        "DynamicTexturePage": False, "edgeFiltering": False, "For3D": False,
        "frames": [
            {"$GMSpriteFrame": "", "%Name": frame_id, "name": frame_id,
             "resourceType": "GMSpriteFrame", "resourceVersion": "2.0"}
            for frame_id in frame_ids
        ],
        "gridX": 0, "gridY": 0, "height": height, "HTile": False,
        "layers": [{
            "$GMImageLayer": "", "%Name": layer_id, "blendMode": 0,
            "displayName": "default", "isLocked": False,
            "name": layer_id, "opacity": 100.0,
            "resourceType": "GMImageLayer", "resourceVersion": "2.0",
            "visible": True,
        }],
        "name": name, "nineSlice": None, "origin": 4,
        "parent": {"name": "Sprites", "path": "folders/Sprites.yy"},
        "preMultiplyAlpha": False, "resourceType": "GMSprite",
        "resourceVersion": "2.0", "sequence": sequence,
        "swatchColours": None, "swfPrecision": 2.525,
        "textureGroupId": {"name": "Default", "path": "texturegroups/Default"},
        "type": 0, "VTile": False, "width": width,
    }

def _sprite_inputs(image_paths: list[str], fps: float | None) -> tuple[list[Path], int, int]:
    if not image_paths or len(image_paths) > 32:
        raise ValueError("A sprite needs 1 to 32 PNG frames")
    if fps is not None and (type(fps) not in (int, float) or not 0 < fps <= 60):
        raise ValueError("Sprite playback speed must be between 0 and 60 FPS")
    sources = [Path(item).expanduser().resolve() for item in image_paths]
    dimensions = {png_size(path) for path in sources}
    if len(dimensions) != 1:
        raise ValueError("All sprite frames must have the same dimensions")
    width, height = dimensions.pop()
    _check_pixel_budget(width, height, len(sources))
    return sources, width, height


def _write_sprite_frames(
    directory: Path, sources: list[Path], frame_ids: list[str], layer_id: str,
    source_size: tuple[int, int],
    target_size: tuple[int, int] | None = None,
    crop_bounds: tuple[int, int, int, int] | None = None,
) -> None:
    staged: list[bytes] = []
    for source in sources:
        raw = source.read_bytes()
        try:
            with Image.open(BytesIO(raw)) as original:
                if original.format != "PNG":
                    raise ValueError(f"Expected a PNG image: {source}")
                if original.size != source_size:
                    raise ValueError(f"PNG dimensions changed while importing: {source}")
                _check_pixel_budget(original.width, original.height, len(sources))
                original.load()
                if target_size is None and crop_bounds is None:
                    content = raw
                else:
                    image = original.crop(crop_bounds) if crop_bounds else original
                    if target_size is not None:
                        image = image.resize(target_size, Image.Resampling.NEAREST)
                    output = BytesIO()
                    image.save(output, format="PNG")
                    content = output.getvalue()
        except (OSError, SyntaxError) as exc:
            raise ValueError(f"Cannot decode PNG image: {source}") from exc
        staged.append(content)
    for content, frame_id in zip(staged, frame_ids):
        _atomic_write(directory / f"{frame_id}.png", content, expected=None)
        layer_path = directory / "layers" / frame_id
        layer_path.mkdir(parents=True)
        _atomic_write(layer_path / f"{layer_id}.png", content, expected=None)


def _cleanup_sprite_frames(
    directory: Path, frame_ids: list[str], layer_ids: list[str],
    originals: dict[Path, bytes] | None = None,
) -> list[str]:
    """Remove frame files without touching changed or unrecognized content."""
    pending: list[str] = []
    for frame_id in frame_ids:
        layer_path = directory / "layers" / frame_id
        paths = [directory / f"{frame_id}.png"] + [
            layer_path / f"{layer_id}.png" for layer_id in layer_ids
        ]
        for path in paths:
            if not path.exists():
                continue
            try:
                if originals is not None:
                    _check_unchanged({path: originals[path]})
                path.unlink()
            except (OSError, ValueError):
                pending.append(path.relative_to(directory).as_posix())
        if layer_path.is_dir():
            try:
                layer_path.rmdir()
            except OSError:
                pending.append(layer_path.relative_to(directory).as_posix())
    return pending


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
    _check_pixel_budget(width, height, len(sources))
    return width, height, target_size, crop_bounds


def _scaled_sprite_geometry(data: dict[str, Any], width: int, height: int) -> dict[str, int | float]:
    old_width, old_height = data["width"], data["height"]
    left = min(width - 1, round(data["bbox_left"] * width / old_width))
    top = min(height - 1, round(data["bbox_top"] * height / old_height))
    return {
        "width": width, "height": height,
        "seqWidth": float(width), "seqHeight": float(height),
        "xorigin": min(width - 1, round(data["sequence"]["xorigin"] * width / old_width)),
        "yorigin": min(height - 1, round(data["sequence"]["yorigin"] * height / old_height)),
        "bbox_left": left,
        "bbox_right": max(left, min(width - 1, round((data["bbox_right"] + 1) * width / old_width) - 1)),
        "bbox_top": top,
        "bbox_bottom": max(top, min(height - 1, round((data["bbox_bottom"] + 1) * height / old_height) - 1)),
    }
