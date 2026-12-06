from __future__ import annotations

import math
import re

from reaper_parser import schema as rpp_schema

from rac.resources import read_text
from rac.rpp.parser import Document, Element, Line, parse

_DEFAULTS_FIXTURE = "defaults/minimal_after_reaper_save.rpp"
MAX_SEMANTIC_DIFF_NODES = 1_000_000
MAX_SEMANTIC_DIFF_DEPTH = 256
_GUID_TOKEN_RE = re.compile(r"^\{[0-9A-Fa-f]{8}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{12}\}$|^\{[0-9A-Fa-f-]+\}$")
_KEY_NAME_RE = re.compile(r"^[A-Z0-9_]+$")
_STRICT_STRING_KEYS = {"NAME", "FILE", "RENDER_FILE", "RENDER_PATTERN", "RECORD_PATH"}
_CHUNK_CONTEXT_MAP = {
    "REAPER_PROJECT": "project",
    "TRACK": "track",
    "ITEM": "item",
    "SOURCE": "source",
    "FXCHAIN": "fx",
    "MASTERFXLIST": "fx",
}


def _load_defaults() -> dict[str, tuple[str, ...]]:
    doc = parse(read_text(_DEFAULTS_FIXTURE))
    out = {}
    for c in doc.root.children:
        if isinstance(c, Line) and c.key:
            out.setdefault(c.key, tuple(c.values))
    return out


def _iter_lines(el: Element):
    for c in el.children:
        if isinstance(c, Line):
            yield c
        else:
            yield from _iter_lines(c)


def _is_float(s: str) -> bool:
    try:
        return math.isfinite(float(s))
    except ValueError:
        return False


def _is_string_field(context: str, key: str, index_1based: int) -> bool:
    if key in _STRICT_STRING_KEYS:
        return True
    meta = rpp_schema.field_meta(context, key, index_1based)
    return bool(meta and meta.get("type") == "string")


def _line_eq(
    a: Line,
    b: Line,
    float_tol: float,
    strict_guid: bool = False,
    context: str = "project",
) -> bool:
    if a.key != b.key or len(a.values) != len(b.values):
        return False
    for idx, (x, y) in enumerate(zip(a.values, b.values), start=1):
        if x == y:
            continue
        if not strict_guid and _GUID_TOKEN_RE.match(x) and _GUID_TOKEN_RE.match(y):
            continue
        if not _is_string_field(context, a.key, idx) and _is_float(x) and _is_float(y):
            if abs(float(x) - float(y)) <= float_tol:
                continue
        return False
    return True


def _attrs_eq(a: list[str], b: list[str], strict_guid: bool = False) -> bool:
    if len(a) != len(b):
        return False
    for x, y in zip(a, b):
        if x == y:
            continue
        if not strict_guid and _GUID_TOKEN_RE.match(x) and _GUID_TOKEN_RE.match(y):
            continue
        return False
    return True


def _context_for_tag(tag: str, parent_ctx: str) -> str:
    if tag in _CHUNK_CONTEXT_MAP:
        return _CHUNK_CONTEXT_MAP[tag]
    if tag.endswith("ENV") or tag.endswith("ENV2") or tag == "PARMENV":
        return "envelope"
    return parent_ctx


def _diff_children(
    a: Element,
    b: Element,
    path: str,
    float_tol: float,
    defaults: dict,
    diffs: list,
    strict_guid: bool,
    state: list[int],
    depth: int = 0,
    context: str = "project",
):
    if depth > MAX_SEMANTIC_DIFF_DEPTH:
        raise ValueError(f"semantic diff nesting exceeds the {MAX_SEMANTIC_DIFF_DEPTH} level safety limit")
    state[0] += 1
    if state[0] > MAX_SEMANTIC_DIFF_NODES:
        raise ValueError(f"semantic diff exceeds the {MAX_SEMANTIC_DIFF_NODES} node safety limit")
    ca = [c for c in a.children if isinstance(c, Element)]
    cb = [c for c in b.children if isinstance(c, Element)]
    if len(ca) != len(cb):
        diffs.append(f"{path}: chunk 数不同 {len(ca)} vs {len(cb)}")
    for i, (x, y) in enumerate(zip(ca, cb)):
        if x.tag != y.tag:
            diffs.append(f"{path}>[{i}]: tag {x.tag} != {y.tag}")
            continue
        if not _attrs_eq(x.attrs, y.attrs, strict_guid):
            diffs.append(f"{path}>{x.tag}[{i}]: attrs {x.attrs} != {y.attrs}")
        child_ctx = _context_for_tag(x.tag, context)
        _diff_children(
            x,
            y,
            f"{path}>{x.tag}[{i}]",
            float_tol,
            defaults,
            diffs,
            strict_guid,
            state,
            depth + 1,
            child_ctx,
        )

    la: dict[str, list[Line]] = {}
    lb: dict[str, list[Line]] = {}
    for child in a.children:
        if isinstance(child, Line) and child.key:
            la.setdefault(child.key, []).append(child)
    for child in b.children:
        if isinstance(child, Line) and child.key:
            lb.setdefault(child.key, []).append(child)
    keys = list(dict.fromkeys((*la.keys(), *lb.keys())))
    for key in keys:
        xa = la.get(key, [])
        xb = lb.get(key, [])
        for i in range(max(len(xa), len(xb))):
            va = xa[i] if i < len(xa) else None
            vb = xb[i] if i < len(xb) else None
            if va is None:
                if _is_default(key, vb.values, defaults, path):
                    continue
                diffs.append(f"{path}: {key}[{i}] 仅右存在: {vb.values}")
            elif vb is None:
                if _is_default(key, va.values, defaults, path):
                    continue
                diffs.append(f"{path}: {key}[{i}] 仅左存在: {va.values}")
            elif not _line_eq(va, vb, float_tol, strict_guid, context):
                diffs.append(f"{path}: {key}[{i}]: {va.values} != {vb.values}")


def _is_default(key: str, values: list[str], defaults: dict, path: str) -> bool:
    if path != "root":
        return False
    if not values or not _KEY_NAME_RE.match(key):
        return False
    d = defaults.get(key)
    return d is not None and tuple(values) == d


def semantic_diff(
    doc_a: Document,
    doc_b: Document,
    *,
    float_tol: float = 1e-4,
    use_defaults: bool = True,
    strict_guid: bool = False,
) -> list[str]:
    if isinstance(float_tol, bool) or not isinstance(float_tol, (int, float)) or not math.isfinite(float(float_tol)) or float_tol < 0:
        raise ValueError(f"float_tol must be a finite nonnegative number, got {float_tol!r}")
    tol = float(float_tol)
    defaults = _load_defaults() if use_defaults else {}
    diffs: list[str] = []
    if not _attrs_eq(doc_a.root.attrs, doc_b.root.attrs, strict_guid):
        diffs.append(f"root attrs: {doc_a.root.attrs} != {doc_b.root.attrs}")
    _diff_children(
        doc_a.root,
        doc_b.root,
        "root",
        tol,
        defaults,
        diffs,
        strict_guid,
        [0],
        0,
        _context_for_tag(doc_a.root.tag, "project"),
    )
    return diffs
