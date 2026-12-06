from __future__ import annotations

import math
import uuid

from .parser import Document, Element, Line, quote_value
from .schema import validate_value


def _mark(doc: Document, *nodes):
    doc.touch()
    for n in nodes:
        n.dirty = True


def _require_finite(value: float, label: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(float(value)):
        raise ValueError(f"{label} must be a finite number, got {value!r}")
    return float(value)


def _is_marker_not_region(line: Line) -> bool:
    return len(line.values) < 4 or (int(line.values[3]) & 1) == 0 if line.values and line.values[3:4] and line.values[3].lstrip("+-").isdigit() else True


def set_value(doc: Document, line: Line, index: int, value: str, *, section: str | None = None) -> Line:
    if isinstance(index, bool) or not isinstance(index, int):
        raise TypeError(f"index must be int, got {type(index).__name__}")
    if index < 0:
        raise IndexError(index)
    text = str(value)
    quote_value(text)
    if section:
        err = validate_value(section, line.key, index + 1, text)
        if err:
            raise ValueError(err)
    while len(line.values) <= index:
        line.values.append("")
    if line.values[index] != text:
        line.values[index] = text
        _mark(doc, line)
    return line


def ensure_line(doc: Document, parent: Element, key: str, values: list[str] | None = None, indent: str = "  ") -> Line:
    existing = parent.find_line(key)
    if existing is not None:
        return existing
    line = Line(key=key, values=list(values) if values else [], raw=indent + key, dirty=True)
    parent.children.append(line)
    _mark(doc, line)
    return line


def set_track_name(doc: Document, track: Element, name: str) -> None:
    line = track.find_line("NAME") or ensure_line(doc, track, "NAME", indent="    ")
    set_value(doc, line, 0, name)


def set_track_volume(doc: Document, track: Element, linear: float) -> None:
    gain = _require_finite(linear, "linear volume")
    if gain < 0:
        raise ValueError(f"linear volume must be >= 0, got {linear!r}")
    line = track.find_line("VOLPAN") or ensure_line(doc, track, "VOLPAN", ["1", "0", "-1", "-1", "1"], indent="    ")
    set_value(doc, line, 0, f"{gain:g}", section="track")


def set_track_pan(doc: Document, track: Element, pan: float) -> None:
    val = _require_finite(pan, "pan")
    if val < -1.0 or val > 1.0:
        raise ValueError(f"pan must be in [-1, 1], got {pan!r}")
    line = track.find_line("VOLPAN") or ensure_line(doc, track, "VOLPAN", ["1", "0", "-1", "-1", "1"], indent="    ")
    set_value(doc, line, 1, f"{val:g}", section="track")


def set_track_mute(doc: Document, track: Element, muted: bool) -> None:
    line = track.find_line("MUTESOLO") or ensure_line(doc, track, "MUTESOLO", ["0", "0", "0"], indent="    ")
    set_value(doc, line, 0, "1" if muted else "0")


def set_item_position(doc: Document, item: Element, seconds: float) -> None:
    pos = _require_finite(seconds, "item position")
    if pos < 0:
        raise ValueError(f"item position must be >= 0, got {seconds!r}")
    line = item.find_line("POSITION")
    if line is None:
        raise ValueError("item has no POSITION line")
    set_value(doc, line, 0, f"{pos:g}", section="item")


def set_item_length(doc: Document, item: Element, seconds: float) -> None:
    length = _require_finite(seconds, "item length")
    if length <= 0:
        raise ValueError(f"item length must be > 0, got {seconds!r}")
    line = item.find_line("LENGTH")
    if line is None:
        raise ValueError("item has no LENGTH line")
    set_value(doc, line, 0, f"{length:g}", section="item")


def set_marker(doc: Document, index: int, pos: float, name: str) -> Line:
    if isinstance(index, bool) or not isinstance(index, int) or index < 0:
        raise ValueError(f"marker index must be a non-negative integer, got {index!r}")
    position = _require_finite(pos, "marker position")
    if position < 0:
        raise ValueError(f"marker position must be >= 0, got {pos!r}")
    quote_value(name)
    for line in doc.root.find_lines("MARKER"):
        if line.values and line.values[0] == str(index) and _is_marker_not_region(line):
            set_value(doc, line, 1, f"{position:g}", section="project")
            set_value(doc, line, 2, name, section="project")
            return line
    line = Line(
        key="MARKER",
        values=[str(index), f"{position:g}", name, "0", "0", "1", "B", "{%s}" % str(uuid.uuid4()).upper(), "0", "2"],
        raw="  MARKER",
        dirty=True,
    )
    doc.root.children.append(line)
    _mark(doc, line)
    return line


def delete_marker(doc: Document, index: int) -> bool:
    if isinstance(index, bool) or not isinstance(index, int) or index < 0:
        raise ValueError(f"marker index must be a non-negative integer, got {index!r}")
    removed = False
    kept = []
    for node in doc.root.children:
        if isinstance(node, Line) and node.key == "MARKER" and node.values and node.values[0] == str(index) and _is_marker_not_region(node):
            removed = True
            continue
        kept.append(node)
    if removed:
        doc.root.children = kept
        doc.touch()
    return removed
