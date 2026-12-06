from __future__ import annotations

import copy
from functools import lru_cache
from importlib.resources import files
import json
from pathlib import Path
import re

SCHEMA_PATH = files("reaper_parser").joinpath("data/rpp_schema.json")
_TAKE_ITEM_SHARED_KEYS = {"PLAYRATE", "CHANMODE", "TKM", "SM", "TMINFO", "TM"}


def _lookup_entry(keys: dict, section: str, key: str) -> dict | None:
    direct = keys.get(f"{section}:{key}")
    if direct:
        return direct
    found = next(
        (e for e in keys.values() if e.get("context", e["section"]) == section and key in e.get("tokens", [])),
        None,
    )
    if found is not None:
        return found
    if section == "take" and key in _TAKE_ITEM_SHARED_KEYS:
        return keys.get(f"item:{key}")
    return None


@lru_cache(maxsize=8)
def _load_cached(cache_key: str | None) -> dict:
    p = Path(cache_key) if cache_key else SCHEMA_PATH
    return json.loads(p.read_text(encoding="utf-8"))


def _schema_ref(path: str | Path | None = None) -> dict:
    key = str(Path(path).expanduser().resolve()) if path else None
    return _load_cached(key)


def load(path: str | Path | None = None) -> dict:
    return copy.deepcopy(_schema_ref(path))


def key_meta(section: str, key: str, path: str | Path | None = None) -> dict | None:
    found = _lookup_entry(_schema_ref(path)["keys"], section, key)
    return copy.deepcopy(found) if found is not None else None


def field_meta(section: str, key: str, index: int, path: str | Path | None = None) -> dict | None:
    meta = _lookup_entry(_schema_ref(path)["keys"], section, key)
    if not meta:
        return None
    for f in meta["fields"]:
        if f["index"] == index:
            return copy.deepcopy(f)
    return None


def field_description(section: str, key: str, index: int, path: str | Path | None = None) -> str | None:
    f = field_meta(section, key, index, path)
    return f["description"] if f else None


_INT_RE = re.compile(r"^[+-]?\d+$")
_FLOAT_RE = re.compile(r"^[+-]?(\d+(\.\d*)?|\.\d+)([eE][+-]?\d+)?$")
_GUID_RE = re.compile(r"^\{[0-9A-Fa-f]{8}(?:-[0-9A-Fa-f]{4}){3}-[0-9A-Fa-f]{12}\}$")
_EXACT_EQ = re.compile(r"^(-?\d+)\s*=\s*")
_EXACT_DASH = re.compile(r"^(-?\d+)\s+-\s+")


def _enum_allowed(enum_candidates: list[str]) -> set[str] | None:
    allowed = set()
    for item in enum_candidates:
        if item.startswith("+"):
            return None
        m = _EXACT_EQ.match(item) or _EXACT_DASH.match(item)
        if not m:
            return None
        allowed.add(m.group(1))
    return allowed if allowed else None


def validate_value(section: str, key: str, index: int, value: str, path: str | Path | None = None) -> str | None:
    f = field_meta(section, key, index, path)
    if not f:
        return None
    t = (f.get("type") or "").lower()
    if "guid" in t and not _GUID_RE.match(value):
        return f"{section}:{key}[{index}] expects GUID, got {value!r}"
    if "int" in t and "float" not in t and not _INT_RE.match(value):
        return f"{section}:{key}[{index}] expects int, got {value!r}"
    if "float" in t and not _FLOAT_RE.match(value):
        return f"{section}:{key}[{index}] expects float, got {value!r}"
    return None


def enum_check(section: str, key: str, index: int, value: str, path: str | Path | None = None) -> str | None:
    f = field_meta(section, key, index, path)
    if not f or not f.get("enum_candidates"):
        return None
    allowed = _enum_allowed(f["enum_candidates"])
    if allowed is not None and value not in allowed:
        return (
            f"enum warning: {section}:{key}[{index}] value {value!r} "
            f"not documented in {sorted(allowed)} (may still be legal)"
        )
    return None


def validate_line(section: str, line, path: str | Path | None = None) -> list[str]:
    errors = []
    for i, v in enumerate(line.values):
        err = validate_value(section, line.key, i + 1, v, path)
        if err:
            errors.append(err)
    return errors
