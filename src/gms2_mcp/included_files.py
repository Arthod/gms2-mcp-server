"""Safe paths and byte snapshots for GameMaker Included Files."""

from __future__ import annotations

import difflib
import hashlib
import re
from pathlib import Path
from typing import Any

MAX_INCLUDED_BYTES = 32 * 1024 * 1024
MAX_READ_TEXT_BYTES = 128 * 1024
_SEGMENT = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]*\Z")
_WINDOWS_RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)),
                     *(f"LPT{i}" for i in range(1, 10))}


def included_path(root: Path, relative: str) -> Path:
    """Resolve a path strictly beneath datafiles, without platform-sensitive names."""
    if not isinstance(relative, str) or not relative or len(relative) > 240 \
            or "\\" in relative or ":" in relative:
        raise ValueError("Included File path must be relative to datafiles")
    parts = relative.split("/")
    if len(parts) > 8 or any(
        len(part) > 128 or not _SEGMENT.fullmatch(part) or part.endswith(".")
        or part.split(".")[0].upper() in _WINDOWS_RESERVED
        for part in parts
    ):
        raise ValueError("Included File path contains an unsafe segment")
    base = (root / "datafiles").resolve()
    if not base.is_relative_to(root.resolve()):
        raise ValueError("datafiles directory leaves project")
    target = (base.joinpath(*parts)).resolve()
    if not target.is_relative_to(base):
        raise ValueError("Included File path leaves datafiles")
    return target


def included_relative(entry: Any) -> str:
    """Convert one GameMaker metadata entry to a path below datafiles."""
    if not isinstance(entry, dict) or entry.get("resourceType") != "GMIncludedFile":
        raise ValueError("Invalid Included File metadata entry")
    directory, name = entry.get("filePath"), entry.get("name")
    if not isinstance(directory, str) or not directory.startswith("datafiles") \
            or not isinstance(name, str):
        raise ValueError("Invalid Included File metadata path")
    if directory == "datafiles":
        return name
    if not directory.startswith("datafiles/"):
        raise ValueError("Included File metadata path leaves datafiles")
    return directory[len("datafiles/"):] + "/" + name


def included_entry(relative: str) -> dict[str, Any]:
    parts = relative.split("/")
    name = parts[-1]
    directory = "datafiles" + ("/" + "/".join(parts[:-1]) if len(parts) > 1 else "")
    return {"$GMIncludedFile": "", "%Name": name, "CopyToMask": -1,
            "filePath": directory, "name": name,
            "resourceType": "GMIncludedFile", "resourceVersion": "2.0"}


def source_bytes(source_path: str) -> bytes:
    source = Path(source_path).expanduser().resolve()
    if not source.is_file():
        raise ValueError(f"Included File source not found: {source}")
    size = source.stat().st_size
    if size > MAX_INCLUDED_BYTES:
        raise ValueError("Included File exceeds the 32 MiB limit")
    content = source.read_bytes()
    if len(content) != size or len(content) > MAX_INCLUDED_BYTES:
        raise ValueError(f"Included File source changed while reading: {source}")
    return content


def replacement_revision(path: str, project: bytes, old: bytes, new: bytes) -> str:
    digest = hashlib.sha256()
    for content in (path.encode("utf-8"), project, old, new):
        digest.update(len(content).to_bytes(8, "big"))
        digest.update(content)
    return digest.hexdigest()


def text_diff(old: bytes, new: bytes) -> str | None:
    if max(len(old), len(new)) > MAX_READ_TEXT_BYTES:
        return None
    try:
        before, after = old.decode("utf-8"), new.decode("utf-8")
    except UnicodeDecodeError:
        return None
    lines = difflib.unified_diff(before.splitlines(keepends=True),
                                 after.splitlines(keepends=True),
                                 fromfile="current", tofile="replacement")
    return "".join(lines)[:12000]
