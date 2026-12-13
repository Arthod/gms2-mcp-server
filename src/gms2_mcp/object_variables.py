"""Serialization for GameMaker object variable definitions."""

import math
import re
from typing import Literal

VariableType = Literal["real", "integer", "string", "boolean", "expression", "asset", "colour"]
VariableValue = str | int | float | bool

_TYPE_IDS = {"real": 0, "integer": 1, "string": 2, "boolean": 3,
             "expression": 4, "asset": 5, "colour": 7}
TYPE_NAMES = {number: name for name, number in _TYPE_IDS.items()}


def variable_value(kind: str, value: VariableValue) -> str:
    if kind == "boolean" and type(value) is bool:
        return "1" if value else "0"
    if kind == "integer" and type(value) is int and -(2**63) <= value < 2**63:
        return str(value)
    if kind == "real" and (type(value) is float
                           or (type(value) is int and abs(value) <= 2**53)) and math.isfinite(value):
        return str(value)
    if kind == "string" and isinstance(value, str):
        return value
    if kind in {"expression", "asset"} and isinstance(value, str) and value.strip():
        return value
    if kind == "colour" and isinstance(value, str) and re.fullmatch(r"\$[0-9A-Fa-f]{8}", value):
        return value
    raise ValueError(f"Invalid default for {kind} object variable")


def variable_metadata(name: str, kind: VariableType, value: str) -> dict:
    return {
        "$GMObjectProperty": "", "%Name": name, "name": name, "varType": _TYPE_IDS[kind],
        "value": value, "rangeEnabled": False, "rangeMin": 0.0, "rangeMax": 10.0,
        "listItems": [], "multiselect": False, "filters": [],
        "resourceType": "GMObjectProperty", "resourceVersion": "2.0",
    }
