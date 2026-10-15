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
        return json.load(f)


def save_manifest(yyp_path: Path, manifest: dict) -> None:
    with open(yyp_path, "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2)
        f.write("\n")


def register_resource(manifest: dict, name: str, path: str) -> None:
    """Add a resource entry to the .yyp manifest's flat resources list.
    No-ops if a resource with this name is already registered (rather than
    creating a duplicate entry, which confuses the IDE)."""
    entries = manifest.setdefault("resources", [])
    for entry in entries:
        if entry.get("id", {}).get("name") == name:
            return
    entries.append({"id": {"name": name, "path": path}})


def remove_resource(manifest: dict, name: str) -> bool:
    """Remove a resource entry from the .yyp manifest by name.
    Returns True if an entry was actually removed."""
    entries = manifest.get("resources", [])
    before = len(entries)
    manifest["resources"] = [e for e in entries if e.get("id", {}).get("name") != name]
    return len(manifest["resources"]) != before


def has_folder(manifest: dict, folder_name: str) -> bool:
    """Check whether a folder (e.g. 'Sprites') exists in the project's
    asset-browser folder tree, so callers can warn rather than silently
    point a new resource's "parent" at a folder that isn't there."""
    target = f"folders/{folder_name}.yy"
    return any(f.get("folderPath") == target for f in manifest.get("Folders", []))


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