"""GameMaker object-event identifiers and GML filenames.

Event categories and subevents follow GameMaker's Object Events and Async Events
manual pages. The numeric metadata is also checked against existing .yy projects.
"""

from __future__ import annotations

import re
from typing import Any


EVENT_TYPES = {
    "Create": (0, "Create"),
    "Destroy": (1, "Destroy"),
    "Alarm": (2, "Alarm"),
    "Step": (3, "Step"),
    "Collision": (4, "Collision"),
    "Keyboard": (5, "Keyboard"),
    "Mouse": (6, "Mouse"),
    "Other": (7, "Other"),
    "Async": (7, "Other"),
    "Draw": (8, "Draw"),
    "Draw GUI": (8, "Draw"),
    "Key Press": (9, "KeyPress"),
    "Key Release": (10, "KeyRelease"),
    "Clean Up": (12, "CleanUp"),
    "Gesture": (13, "Gesture"),
}
TYPE_NAMES = {value[0]: name for name, value in EVENT_TYPES.items()
              if name not in {"Async", "Draw GUI"}}
FIXED_NUMBERS = {"Create": 0, "Destroy": 0, "Clean Up": 0, "Draw GUI": 64,
                 "Collision": 0}
DEFAULT_NUMBERS = {"Step": 0, "Draw": 0}
VALID_NUMBERS = {
    "Alarm": set(range(12)),
    "Step": {0, 1, 2},
    "Mouse": {*range(12), *range(50, 59), 60, 61},
    "Other": {*range(12), *range(14, 30), *range(30, 38),
              *range(40, 48), 58, 59, *range(60, 64), *range(66, 77), 80},
    "Async": {*range(60, 64), *range(66, 77), 80},
    "Draw": {0, 64, 65, *range(72, 78)},
    "Gesture": {*range(13), *range(64, 77)},
}


def event_spec(
    event_name: str, event_number: int | None = None, collision_object: str | None = None,
) -> tuple[int, int, str]:
    """Validate a named event and return its metadata IDs and GML filename."""
    if event_name not in EVENT_TYPES:
        raise ValueError(f"Unsupported event type: {event_name}")
    if event_number is None:
        event_number = DEFAULT_NUMBERS.get(event_name)
    if event_number is not None and type(event_number) is not int:
        raise ValueError("event_number must be an integer")
    fixed = FIXED_NUMBERS.get(event_name)
    if fixed is not None:
        if event_number is not None and event_number != fixed:
            raise ValueError(f"{event_name} requires event_number {fixed}")
        event_number = fixed
    elif type(event_number) is not int or event_number not in VALID_NUMBERS.get(
        event_name, set(range(256)) if event_name in {"Keyboard", "Key Press", "Key Release"} else set()
    ):
        raise ValueError(f"Invalid or missing event_number for {event_name}")
    if event_name == "Collision":
        if not collision_object:
            raise ValueError("Collision requires collision_object")
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", collision_object):
            raise ValueError("collision_object must be a resource name")
    elif collision_object is not None:
        raise ValueError("collision_object is only valid for Collision events")
    event_type, prefix = EVENT_TYPES[event_name]
    return event_type, event_number, f"{prefix}_{collision_object if collision_object else event_number}.gml"


def event_identity(event: dict[str, Any]) -> tuple[int | None, int | None, str | None]:
    target = event.get("collisionObjectId")
    collision_object = target.get("name") if isinstance(target, dict) else None
    return event.get("eventType"), event.get("eventNum"), collision_object


def event_description(event: dict[str, Any]) -> dict[str, Any]:
    """Describe an existing event, including files from supported types."""
    event_type, event_number, collision_object = event_identity(event)
    name = TYPE_NAMES.get(event_type)
    if event_type == 7 and event_number in VALID_NUMBERS["Async"]:
        name = "Async"
    elif event_type == 8 and event_number == 64:
        name = "Draw GUI"
    filename = None
    if name:
        try:
            _, _, filename = event_spec(name, event_number, collision_object)
        except ValueError:
            pass
    return {
        "event_name": name or "Unknown", "event_number": event_number,
        "collision_object": collision_object, "event_type": event_type,
        "filename": filename,
    }
