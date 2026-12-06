from __future__ import annotations
import math, re
from reaper_parser import schema as rpp_schema
from rac.resources import read_text
from rac.rpp.parser import Document, Element, Line, parse

MAX_SEMANTIC_DIFF_NODES, MAX_SEMANTIC_DIFF_DEPTH = 1_000_000, 256
_GUID_RE = re.compile(r"^\{[0-9A-Fa-f]{8}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{12}\}$|^\{[0-9A-Fa-f-]+\}$")
_KEY_RE = re.compile(r"^[A-Z0-9_]+$")
_STR_KEYS = {"NAME", "FILE", "RENDER_FILE", "RENDER_PATTERN", "RECORD_PATH"}
_CTX_MAP = {"REAPER_PROJECT": "project", "TRACK": "track", "ITEM": "item", "SOURCE": "source", "FXCHAIN": "fx", "MASTERFXLIST": "fx"}

def _load_defaults() -> dict[str, tuple[str, ...]]:
    out = {}
    for c in parse(read_text("defaults/minimal_after_reaper_save.rpp")).root.children:
        if isinstance(c, Line) and c.key: out.setdefault(c.key, tuple(c.values))
    return out

def _is_float(s: str) -> bool:
    try: return math.isfinite(float(s))
    except ValueError: return False

_is_str_field = lambda ctx, key, idx: key in _STR_KEYS or bool((m := rpp_schema.field_meta(ctx, key, idx)) and m.get("type") == "string")
_attrs_eq = lambda a, b, sg=False: len(a) == len(b) and all(x == y or (not sg and _GUID_RE.match(x) and _GUID_RE.match(y)) for x, y in zip(a, b))
_ctx_for = lambda tag, pctx: _CTX_MAP.get(tag) or ("envelope" if tag.endswith(("ENV", "ENV2")) or tag == "PARMENV" else pctx)
_is_def = lambda key, vals, defs, path: path == "root" and bool(vals) and bool(_KEY_RE.match(key)) and defs.get(key) == tuple(vals)

def _line_eq(a: Line, b: Line, tol: float, sg: bool = False, ctx: str = "project") -> bool:
    return a.key == b.key and len(a.values) == len(b.values) and all(
        x == y or (not sg and _GUID_RE.match(x) and _GUID_RE.match(y)) or (not _is_str_field(ctx, a.key, idx) and _is_float(x) and _is_float(y) and abs(float(x) - float(y)) <= tol)
        for idx, (x, y) in enumerate(zip(a.values, b.values), 1)
    )

def _diff_children(a: Element, b: Element, path: str, tol: float, defs: dict, diffs: list, sg: bool, st: list[int], depth: int = 0, ctx: str = "project"):
    if depth > MAX_SEMANTIC_DIFF_DEPTH: raise ValueError(f"semantic diff nesting exceeds the {MAX_SEMANTIC_DIFF_DEPTH} level safety limit")
    st[0] += 1
    if st[0] > MAX_SEMANTIC_DIFF_NODES: raise ValueError(f"semantic diff exceeds the {MAX_SEMANTIC_DIFF_NODES} node safety limit")
    ca, cb = [c for c in a.children if isinstance(c, Element)], [c for c in b.children if isinstance(c, Element)]
    if len(ca) != len(cb): diffs.append(f"{path}: chunk 数不同 {len(ca)} vs {len(cb)}")
    for i, (x, y) in enumerate(zip(ca, cb)):
        if x.tag != y.tag: diffs.append(f"{path}>[{i}]: tag {x.tag} != {y.tag}"); continue
        if not _attrs_eq(x.attrs, y.attrs, sg): diffs.append(f"{path}>{x.tag}[{i}]: attrs {x.attrs} != {y.attrs}")
        _diff_children(x, y, f"{path}>{x.tag}[{i}]", tol, defs, diffs, sg, st, depth + 1, _ctx_for(x.tag, ctx))
    la, lb = {}, {}
    for c in a.children:
        if isinstance(c, Line) and c.key: la.setdefault(c.key, []).append(c)
    for c in b.children:
        if isinstance(c, Line) and c.key: lb.setdefault(c.key, []).append(c)
    for k in dict.fromkeys((*la.keys(), *lb.keys())):
        xa, xb = la.get(k, []), lb.get(k, [])
        for i in range(max(len(xa), len(xb))):
            va, vb = (xa[i] if i < len(xa) else None), (xb[i] if i < len(xb) else None)
            if va is None and not _is_def(k, vb.values, defs, path): diffs.append(f"{path}: {k}[{i}] 仅右存在: {vb.values}")
            elif vb is None and not _is_def(k, va.values, defs, path): diffs.append(f"{path}: {k}[{i}] 仅左存在: {va.values}")
            elif va is not None and vb is not None and not _line_eq(va, vb, tol, sg, ctx): diffs.append(f"{path}: {k}[{i}]: {va.values} != {vb.values}")

def semantic_diff(doc_a: Document, doc_b: Document, *, float_tol: float = 1e-4, use_defaults: bool = True, strict_guid: bool = False) -> list[str]:
    if isinstance(float_tol, bool) or not isinstance(float_tol, (int, float)) or not math.isfinite(float(float_tol)) or float_tol < 0:
        raise ValueError(f"float_tol must be a finite nonnegative number, got {float_tol!r}")
    diffs = [] if _attrs_eq(doc_a.root.attrs, doc_b.root.attrs, strict_guid) else [f"root attrs: {doc_a.root.attrs} != {doc_b.root.attrs}"]
    _diff_children(doc_a.root, doc_b.root, "root", float(float_tol), _load_defaults() if use_defaults else {}, diffs, strict_guid, [0], 0, _ctx_for(doc_a.root.tag, "project"))
    return diffs
