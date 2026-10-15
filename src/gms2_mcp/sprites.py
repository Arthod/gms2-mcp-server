"""GameMaker sprite metadata for PNG frame imports."""

from __future__ import annotations

import struct
import uuid
from pathlib import Path
from typing import Any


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
        "backdropHeight": 768, "backdropImageOpacity": 0.5,
        "backdropImagePath": "", "backdropWidth": 1366,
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
