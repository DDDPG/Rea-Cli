from __future__ import annotations
import math, uuid
from .parser import Document, Element, Line, quote_value
from .schema import validate_value

def _mark(doc: Document, *nodes):
    doc.touch()
    for n in nodes: n.dirty = True

def _req_fin(v: float, label: str, *, lo: float | None = None, hi: float | None = None, gt: float | None = None) -> float:
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(float(v)): raise ValueError(f"{label} must be a finite number, got {v!r}")
    out = float(v)
    if lo is not None and out < lo: raise ValueError(f"{label} must be >= {lo:g}, got {v!r}")
    if hi is not None and out > hi: raise ValueError(f"{label} must be in [{lo:g}, {hi:g}], got {v!r}")
    if gt is not None and out <= gt: raise ValueError(f"{label} must be > {gt:g}, got {v!r}")
    return out

_is_marker = lambda ln, idx: ln.key == "MARKER" and bool(ln.values) and ln.values[0] == str(idx) and (len(ln.values) < 4 or not ln.values[3].lstrip("+-").isdigit() or (int(ln.values[3]) & 1) == 0)

def set_value(doc: Document, line: Line, index: int, value: str, *, section: str | None = None) -> Line:
    if isinstance(index, bool) or not isinstance(index, int): raise TypeError(f"index must be int, got {type(index).__name__}")
    if index < 0: raise IndexError(index)
    text = str(value); quote_value(text)
    if section and (err := validate_value(section, line.key, index + 1, text)): raise ValueError(err)
    while len(line.values) <= index: line.values.append("")
    if line.values[index] != text: line.values[index] = text; _mark(doc, line)
    return line

def ensure_line(doc: Document, parent: Element, key: str, values: list[str] | None = None, indent: str = "  ") -> Line:
    if (ex := parent.find_line(key)) is not None: return ex
    line = Line(key, list(values) if values else [], indent + key, True); parent.children.append(line); _mark(doc, line); return line

set_track_name = lambda doc, tr, name: set_value(doc, ensure_line(doc, tr, "NAME", indent="    "), 0, name) and None
set_track_volume = lambda doc, tr, lin: set_value(doc, ensure_line(doc, tr, "VOLPAN", ["1", "0", "-1", "-1", "1"], "    "), 0, f"{_req_fin(lin, 'linear volume', lo=0.0):g}", section="track") and None
set_track_pan = lambda doc, tr, pan: set_value(doc, ensure_line(doc, tr, "VOLPAN", ["1", "0", "-1", "-1", "1"], "    "), 1, f"{_req_fin(pan, 'pan', lo=-1.0, hi=1.0):g}", section="track") and None
set_track_mute = lambda doc, tr, muted: set_value(doc, ensure_line(doc, tr, "MUTESOLO", ["0", "0", "0"], "    "), 0, "1" if muted else "0") and None

def _item_line(item: Element, key: str) -> Line:
    if (ln := item.find_line(key)) is None: raise ValueError(f"item has no {key} line")
    return ln

set_item_position = lambda doc, item, sec: set_value(doc, _item_line(item, "POSITION"), 0, f"{_req_fin(sec, 'item position', lo=0.0):g}", section="item") and None
set_item_length = lambda doc, item, sec: set_value(doc, _item_line(item, "LENGTH"), 0, f"{_req_fin(sec, 'item length', gt=0.0):g}", section="item") and None

def _req_mk_idx(index: int) -> int:
    if isinstance(index, bool) or not isinstance(index, int) or index < 0: raise ValueError(f"marker index must be a non-negative integer, got {index!r}")
    return index

def set_marker(doc: Document, index: int, pos: float, name: str) -> Line:
    _req_mk_idx(index); p = _req_fin(pos, "marker position", lo=0.0); quote_value(name)
    for ln in doc.root.find_lines("MARKER"):
        if _is_marker(ln, index):
            set_value(doc, ln, 1, f"{p:g}", section="project"); return set_value(doc, ln, 2, name, section="project")
    ln = Line("MARKER", [str(index), f"{p:g}", name, "0", "0", "1", "B", f"{{{str(uuid.uuid4()).upper()}}}", "0", "2"], "  MARKER", True)
    doc.root.children.append(ln); _mark(doc, ln); return ln

def delete_marker(doc: Document, index: int) -> bool:
    _req_mk_idx(index); kept = [n for n in doc.root.children if not (isinstance(n, Line) and _is_marker(n, index))]
    if len(kept) == len(doc.root.children): return False
    doc.root.children = kept; doc.touch(); return True
