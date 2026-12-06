from __future__ import annotations
import copy, json, re
from functools import lru_cache
from importlib.resources import files
from pathlib import Path

SCHEMA_PATH = files("reaper_parser").joinpath("data/rpp_schema.json")
_TAKE_ITEM_SHARED_KEYS = {"PLAYRATE", "CHANMODE", "TKM", "SM", "TMINFO", "TM"}
_INT_RE, _FLOAT_RE = re.compile(r"^[+-]?\d+$"), re.compile(r"^[+-]?(\d+(\.\d*)?|\.\d+)([eE][+-]?\d+)?$")
_GUID_RE, _ENUM_RE = re.compile(r"^\{[0-9A-Fa-f]{8}(?:-[0-9A-Fa-f]{4}){3}-[0-9A-Fa-f]{12}\}$"), re.compile(r"^(-?\d+)(?:\s*=\s*|\s+-\s+)")

def _lookup_entry(keys: dict, section: str, key: str) -> dict | None:
    if direct := keys.get(f"{section}:{key}"): return direct
    found = next((e for e in keys.values() if e.get("context", e["section"]) == section and key in e.get("tokens", [])), None)
    return found if found is not None else (keys.get(f"item:{key}") if section == "take" and key in _TAKE_ITEM_SHARED_KEYS else None)

@lru_cache(maxsize=8)
def _load_cached(cache_key: str | None) -> dict:
    return json.loads((Path(cache_key) if cache_key else SCHEMA_PATH).read_text(encoding="utf-8"))

_schema_ref = lambda path=None: _load_cached(str(Path(path).expanduser().resolve()) if path else None)
load = lambda path=None: copy.deepcopy(_schema_ref(path))
key_meta = lambda section, key, path=None: copy.deepcopy(f) if (f := _lookup_entry(_schema_ref(path)["keys"], section, key)) is not None else None
field_meta = lambda section, key, index, path=None: copy.deepcopy(f) if (m := _lookup_entry(_schema_ref(path)["keys"], section, key)) and (f := next((x for x in m["fields"] if x["index"] == index), None)) is not None else None
field_description = lambda section, key, index, path=None: f["description"] if (f := field_meta(section, key, index, path)) else None

def validate_value(section: str, key: str, index: int, value: str, path: str | Path | None = None) -> str | None:
    if not (f := field_meta(section, key, index, path)): return None
    t = (f.get("type") or "").lower()
    if "guid" in t and not _GUID_RE.match(value): return f"{section}:{key}[{index}] expects GUID, got {value!r}"
    if "int" in t and "float" not in t and not _INT_RE.match(value): return f"{section}:{key}[{index}] expects int, got {value!r}"
    return f"{section}:{key}[{index}] expects float, got {value!r}" if "float" in t and not _FLOAT_RE.match(value) else None

def enum_check(section: str, key: str, index: int, value: str, path: str | Path | None = None) -> str | None:
    f = field_meta(section, key, index, path)
    if not f or not (cands := f.get("enum_candidates")): return None
    allowed = set()
    for item in cands:
        if item.startswith("+") or not (m := _ENUM_RE.match(item)): return None
        allowed.add(m.group(1))
    return f"enum warning: {section}:{key}[{index}] value {value!r} not documented in {sorted(allowed)} (may still be legal)" if allowed and value not in allowed else None

validate_line = lambda section, line, path=None: [err for i, v in enumerate(line.values) if (err := validate_value(section, line.key, i + 1, v, path))]
