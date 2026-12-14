"""Tile set metadata and bounded GameMaker tile-map cell encoding."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

MAX_TILE_CELLS = 262_144
MAX_EDIT_CELLS = 4_096
TILE_INDEX_MASK = (1 << 19) - 1
MAX_TILE_VALUE = (1 << 31) - 1


def check_tile_indices(cells: Iterable[int], count: object) -> None:
    if type(count) is not int or count <= 0 or any(value & TILE_INDEX_MASK >= count for value in cells):
        raise ValueError("Tile value uses an index outside the tile set")


def tileset_metadata(
    name: str, sprite_name: str, sprite_path: str,
    sprite_width: int, sprite_height: int, tile_width: int, tile_height: int,
) -> dict[str, Any]:
    """Build the plain, non-animated tileset format used by GameMaker."""
    if any(type(value) is not int or value <= 0 for value in
           (sprite_width, sprite_height, tile_width, tile_height)):
        raise ValueError("Sprite and tile dimensions must be positive integers")
    if sprite_width % tile_width or sprite_height % tile_height:
        raise ValueError("Sprite dimensions must be exact multiples of tile dimensions")
    columns, rows = sprite_width // tile_width, sprite_height // tile_height
    count = columns * rows
    if not 2 <= count <= 8192:
        raise ValueError("Tile set must contain between 2 and 8192 cells, including tile 0")
    return {
        "$GMTileSet": "", "%Name": name,
        "autoTileSets": [], "macroPageTiles": {
            "SerialiseWidth": 0, "SerialiseHeight": 0, "TileSerialiseData": [],
        },
        "name": name, "out_columns": columns,
        "out_tilehborder": 2, "out_tilevborder": 2,
        "parent": {"name": "Tile Sets", "path": "folders/Tile Sets.yy"},
        "resourceType": "GMTileSet", "resourceVersion": "2.0",
        "spriteId": {"name": sprite_name, "path": sprite_path},
        "spriteNoExport": False, "textureGroupId": {
            "name": "Default", "path": "texturegroups/Default",
        },
        "tileAnimation": {
            "FrameData": list(range(count)), "SerialiseFrameCount": 1,
        },
        "tileAnimationFrames": [], "tileAnimationSpeed": 15.0,
        "tile_count": count, "tileHeight": tile_height,
        "tilehsep": 0, "tilevsep": 0, "tileWidth": tile_width,
        "tilexoff": 0, "tileyoff": 0,
    }


def decode_tiles(data: Any) -> tuple[int, int, list[int]]:
    """Decode GameMaker's literal/duplicate-run tile stream with strict bounds."""
    if not isinstance(data, dict) or data.get("TileDataFormat") != 1:
        raise ValueError("Unsupported tile data format")
    width, height = data.get("SerialiseWidth"), data.get("SerialiseHeight")
    if (type(width) is not int or type(height) is not int or width <= 0 or height <= 0
            or width * height > MAX_TILE_CELLS):
        raise ValueError("Invalid or oversized tile map dimensions")
    compressed = data.get("TileCompressedData")
    if not isinstance(compressed, list):
        raise ValueError("TileCompressedData must be an array")
    cells: list[int] = []
    offset = 0
    while offset < len(compressed):
        count = compressed[offset]
        offset += 1
        if type(count) is not int or count == 0:
            raise ValueError("Invalid tile data run length")
        size = abs(count)
        if size > width * height - len(cells):
            raise ValueError("Tile data exceeds declared dimensions")
        values = compressed[offset:offset + (1 if count < 0 else size)]
        if len(values) != (1 if count < 0 else size):
            raise ValueError("Truncated tile data")
        if any(type(value) is not int or not 0 <= value <= MAX_TILE_VALUE for value in values):
            raise ValueError("Invalid tile cell value")
        cells.extend([values[0]] * size if count < 0 else values)
        offset += len(values)
    if len(cells) != width * height:
        raise ValueError("Tile data does not fill declared dimensions")
    return width, height, cells


def encode_tiles(width: int, height: int, cells: list[int]) -> dict[str, Any]:
    """Encode tile cells as bounded runs; preserve every 32 bit tile value."""
    if width * height != len(cells) or width * height > MAX_TILE_CELLS:
        raise ValueError("Tile cell count does not match dimensions")
    packed: list[int] = []
    index = 0
    while index < len(cells):
        end = index + 1
        while end < len(cells) and cells[end] == cells[index]:
            end += 1
        if end - index >= 2:
            packed.extend((index - end, cells[index]))
            index = end
            continue
        start = index
        index += 1
        while index < len(cells):
            if index + 1 < len(cells) and cells[index] == cells[index + 1]:
                break
            index += 1
        packed.append(index - start)
        packed.extend(cells[start:index])
    return {"TileDataFormat": 1, "SerialiseWidth": width,
            "SerialiseHeight": height, "TileCompressedData": packed}


def tile_rectangle(x: int, y: int, values: list[list[int]], width: int, height: int) -> None:
    if not isinstance(values, list) or not values or not isinstance(values[0], list) \
            or not values[0]:
        raise ValueError("Tile rectangle must contain at least one row and column")
    columns = len(values[0])
    tile_region_bounds(x, y, columns, len(values), width, height)
    for row in values:
        if not isinstance(row, list) or len(row) != columns or any(
            type(value) is not int or not 0 <= value <= MAX_TILE_VALUE for value in row
        ):
            raise ValueError("Tile rectangle rows must have equal widths and valid cell values")


def tile_region_bounds(
    x: int, y: int, columns: int, rows: int, width: int, height: int,
) -> None:
    if type(x) is not int or type(y) is not int or x < 0 or y < 0:
        raise ValueError("Tile rectangle origin must be nonnegative integers")
    if (type(columns) is not int or type(rows) is not int or columns <= 0 or rows <= 0
            or columns * rows > MAX_EDIT_CELLS or x + columns > width
            or y + rows > height):
        raise ValueError("Tile rectangle is out of bounds or exceeds 4096 cells")
