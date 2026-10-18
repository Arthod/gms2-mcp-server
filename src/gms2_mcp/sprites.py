"""GameMaker sprite metadata for PNG frame imports."""

from __future__ import annotations

import struct
import uuid
from io import BytesIO
from pathlib import Path
from typing import Any

from PIL import Image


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
