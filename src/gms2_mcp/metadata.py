"""Read and update GameMaker JSON-like metadata with reviewable writes."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from itertools import islice
from pathlib import Path
from typing import Any


class _ReadMetadata(dict):
    """Parsed metadata with the exact bytes it was read from."""

    def __init__(self, data: dict[str, Any], path: Path, original: bytes):
        super().__init__(data)
        self.path = path
        self.original = original


def _revision(files: dict[Path, bytes], root: Path, *, edit: list | None = None) -> str:
    """Fingerprint file snapshots and an optional edit request."""
    digest = hashlib.sha256()
    if edit is not None:
        digest.update(json.dumps(edit, sort_keys=True, separators=(",", ":")).encode("utf-8"))
        digest.update(b"\0")
    for path, content in sorted(files.items(), key=lambda item: item[0].as_posix()):
        digest.update(path.relative_to(root).as_posix().encode("utf-8"))
        digest.update(b"\0")
        digest.update(len(content).to_bytes(8, "big"))
        digest.update(content)
    return digest.hexdigest()


def _check_unchanged(expected: dict[Path, bytes | None]) -> None:
    for path, original in expected.items():
        try:
            current = path.read_bytes()
        except FileNotFoundError:
            current = None
        if current != original:
            raise ValueError(f"File changed since it was read: {path}")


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
        original = path.read_bytes()
        data = json.loads(_without_trailing_commas(original.decode("utf-8-sig")))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"Cannot read GameMaker metadata at {path}: {exc}") from exc
    if not isinstance(data, dict):
        # Invalid metadata shape, not a caller type error.
        raise ValueError(f"Expected a JSON object at {path}")
    return _ReadMetadata(data, path, original)


def _atomic_write(path: Path, content: bytes, *, expected: bytes | None) -> None:
    descriptor, name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    temporary = Path(name)
    try:
        with os.fdopen(descriptor, "wb") as output:
            output.write(content)
        _check_unchanged({path: expected})
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def _read_text_with_bom(path: Path) -> tuple[bytes, str, bytes]:
    """Read GameMaker text while retaining its optional UTF-8 BOM."""
    raw = path.read_bytes()
    bom = b"\xef\xbb\xbf" if raw.startswith(b"\xef\xbb\xbf") else b""
    return bom, raw[len(bom):].decode("utf-8"), raw


def _yy_bytes(data: dict[str, Any]) -> bytes:
    return (json.dumps(data, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def _write_many(changes: dict[Path, bytes | None], expected: dict[Path, bytes | None]) -> None:
    """Apply related file edits and restore earlier files if a later write fails."""
    if changes.keys() != expected.keys():
        raise ValueError("Every file edit needs an original snapshot")
    _check_unchanged(expected)
    written: list[Path] = []
    try:
        for path, content in changes.items():
            if content is None:
                _check_unchanged({path: expected[path]})
                path.unlink(missing_ok=expected[path] is None)
            else:
                _atomic_write(path, content, expected=expected[path])
            written.append(path)
    except (OSError, ValueError):
        rollback_conflicts: list[Path] = []
        for path in reversed(written):
            original = expected[path]
            try:
                _check_unchanged({path: changes[path]})
                if original is None:
                    path.unlink(missing_ok=True)
                else:
                    _atomic_write(path, original, expected=changes[path])
            except (OSError, ValueError):
                rollback_conflicts.append(path)
        if rollback_conflicts:
            names = ", ".join(str(path) for path in rollback_conflicts)
            raise ValueError(f"Could not safely roll back files changed externally: {names}") from None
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
    original = path.read_bytes() if path.exists() else None
    bom = b"\xef\xbb\xbf" if original and original.startswith(b"\xef\xbb\xbf") else b""
    _atomic_write(path, bom + code.encode("utf-8"), expected=original)


def _write_yy(path: Path, data: dict[str, Any]) -> None:
    """Replace one metadata file only after the new content is fully written."""
    if isinstance(data, _ReadMetadata) and data.path == path:
        expected = data.original
    elif path.exists():
        raise ValueError(f"Existing metadata needs its read snapshot: {path}")
    else:
        expected = None
    _atomic_write(path, _yy_bytes(data), expected=expected)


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
    bom, source, original = _read_text_with_bom(path)
    for key, item, occurrence in edits:
        source = _append_yy_array_source(source, path, key, item, occurrence)
    _atomic_write(path, bom + source.encode("utf-8"), expected=original)


def _append_yy_array(path: Path, key: str, item: dict[str, Any], occurrence: int = 0) -> None:
    """Append to a GameMaker array while retaining the file's layout."""
    _append_yy_arrays(path, [(key, item, occurrence)])
