"""
Helpers for reading a GameMaker Studio 2 .yyp project manifest.

The .yyp file is JSON. Its exact schema shifts slightly between GMS2 runtime
versions, so this code reads defensively (uses .get() everywhere) rather than
assuming a fixed shape. Inspect a real .yyp from your target GMS2 version
before relying on any field not handled here.
"""

import json
from pathlib import Path

# Maps the human-friendly resource_type argument to the GMS2 resourceType
# string found inside each resource's own .yy file.
RESOURCE_TYPE_MAP = {
    "objects": "GMObject",
    "scripts": "GMScript",
    "rooms": "GMRoom",
    "sprites": "GMSprite",
}


def load_manifest(yyp_path: Path) -> dict:
    with open(yyp_path, "r", encoding="utf-8-sig") as f:
        return json.loads(_remove_trailing_commas(f.read()))


def _remove_trailing_commas(source: str) -> str:
    """Remove GameMaker's JSON trailing commas without altering strings."""
    result = []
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
            result.append(char)
            continue

        if char == ",":
            next_index = index + 1
            while next_index < len(source) and source[next_index].isspace():
                next_index += 1
            if next_index < len(source) and source[next_index] in "}]":
                continue

        result.append(char)

    return "".join(result)


def _resource_entries(manifest: dict) -> list[dict]:
    # Top-level "resources" is a flat list of {"id": {"name": ..., "path": ...}}
    return manifest.get("resources", [])


def filter_resources(manifest: dict, resource_type: str) -> list[dict]:
    entries = _resource_entries(manifest)
    results = []
    for entry in entries:
        res_id = entry.get("id", {})
        name = res_id.get("name")
        path = res_id.get("path")
        if not name or not path:
            continue
        # The resource's own type isn't in the .yyp entry itself in some
        # versions; infer it from the path (e.g. "objects/o_player/o_player.yy").
        inferred_type = path.split("/")[0] if "/" in path else "unknown"
        if resource_type != "all" and inferred_type != resource_type:
            continue
        results.append({"name": name, "path": path, "category": inferred_type})
    return results


def project_info(manifest: dict, yyp_path: Path) -> dict:
    entries = _resource_entries(manifest)
    counts: dict[str, int] = {}
    for entry in entries:
        path = entry.get("id", {}).get("path", "")
        category = path.split("/")[0] if "/" in path else "unknown"
        counts[category] = counts.get(category, 0) + 1

    return {
        "project_name": yyp_path.stem,
        "yyp_path": str(yyp_path),
        "mvc_version": manifest.get("MVersion") or manifest.get("mvc"),
        "resource_type": manifest.get("resourceType"),
        "resource_counts": counts,
        "total_resources": len(entries),
    }
