from __future__ import annotations
from dataclasses import dataclass
import math
from typing import Any
from . import schema
from .parser import Document, Element, Line, _indent_of, _validate_identifier

_TAKE_ALLOWED_TOKENS = {"NAME", "VOLPAN", "SOFFS", "PLAYRATE", "CHANMODE", "GUID", "TKM", "SM", "TMINFO", "TM"}
_opt_float = lambda v: float(v) if v is not None else None

def _ensure_nonneg_index(index: int) -> int:
    if isinstance(index, bool) or not isinstance(index, int): raise TypeError(f"Field index must be int, got {type(index).__name__}")
    if index < 0: raise IndexError(index)
    return index

def _identity_index(nodes, target):
    for i, node in enumerate(nodes):
        if node is target: return i
    raise ValueError("View is detached from its parent document")

@dataclass(frozen=True)
class FieldValue:
    token: str; index: int; raw: str; metadata: dict | None; location: str
    semantic_status = property(lambda self: self.metadata.get("semantic_status", "unknown") if self.metadata else "unknown")
    write_status = property(lambda self: self.metadata.get("write_status", "unverified") if self.metadata else "unverified")
    @property
    def value(self) -> Any:
        if self.semantic_status == "unknown" or not self.metadata: return self.raw
        kind = (self.metadata.get("type") or "").lower()
        if "float" in kind:
            if not math.isfinite(parsed := float(self.raw)): raise ValueError(f"Non-finite float value in {self.location}[{self.index}]: {self.raw!r}")
            return parsed
        return int(self.raw, 10) if "int" in kind else self.raw

class View:
    context = "project"
    def __init__(self, document: Document, node: Element, start=None, stop=None, *, ranged=False):
        self.document, self.node, self._start, self._stop, self._ranged = document, node, start, stop, ranged
    _bounds = lambda self: (_identity_index(self.node.children, self._start) if self._start is not None else 0, _identity_index(self.node.children, self._stop) if self._stop is not None else len(self.node.children))
    children = property(lambda self: self.node.children[(b := self._bounds())[0] : b[1]])
    _lines = lambda self, key: [c for c in self.children if isinstance(c, Line) and c.key == key]
    _chunks = lambda self, key: [c for c in self.children if isinstance(c, Element) and c.tag == key]
    _meta = lambda self, key, index: schema.field_meta(self.context, key, index)
    envelopes = property(lambda self: [Envelope(self.document, c) for c in self.children if isinstance(c, Element) and ("ENV" in c.tag or c.tag == "PARMENV")])
    raw = lambda self, key, index=0, default=None: (_ensure_nonneg_index(index), rows[0].values[index] if (rows := self._lines(key)) and len(rows[0].values) > index else default)[1]
    _set_or_init = lambda self, key, index, value, init_values: self._insert_line(key, init_values) if not self._lines(key) else self.set_raw(key, index, value)

    def fields(self):
        if not self._ranged:
            for i, v in enumerate(self.node.attrs, 1): yield FieldValue(self.node.tag, i, v, self._meta(self.node.tag, i), f"{self.context}/@{self.node.tag}")
        for row, c in enumerate(self.children):
            if isinstance(c, Line):
                for i, v in enumerate(c.values, 1): yield FieldValue(c.key, i, v, self._meta(c.key, i), f"{self.context}/{c.key}/{row}")

    def _insert_line(self, key: str, values: list[str]) -> Line:
        _validate_identifier(key, "line key"); a, b = self._bounds()
        ins = next((i for i in range(a, b) if (isinstance(self.node.children[i], Line) and self.node.children[i].key == "WAK") or (isinstance(self.node.children[i], Element) and self.node.children[i].tag == "SOURCE")), b)
        line = Line(key, values, _indent_of(self.node.raw_open) + "  " + key, dirty=True); self.node.children.insert(ins, line); self.document.touch(); return line

    def set_raw(self, key, index, value):
        _validate_identifier(key, "line key"); _ensure_nonneg_index(index); text = str(value)
        if "\n" in text or "\r" in text or "\x00" in text: raise ValueError("Use a text chunk for multiline values and omit NUL bytes")
        if not (rows := self._lines(key)):
            if index != 0: raise ValueError("Cannot invent preceding fields")
            self._insert_line(key, [text]); return
        line = rows[0]
        if index > len(line.values): raise ValueError("Missing preceding fields; supply a complete raw row")
        if index == len(line.values): line.values.append(text)
        elif line.values[index] == text: return
        else: line.values[index] = text
        line.dirty = True; self.document.touch()

    def set_field(self, key, index, value):
        if isinstance(index, bool) or not isinstance(index, int) or index < 1: raise IndexError(index)
        if not (meta := self._meta(key, index)) or meta.get("write_status") != "verified": raise ValueError(f"No verified write contract for {self.context}/{key}[{index}]")
        if err := schema.validate_value(self.context, key, index, str(value)): raise ValueError(err)
        self.set_raw(key, index - 1, value)

    def remove(self):
        if not self._ranged: raise ValueError("Only a range can be removed using this method")
        a, b = self._bounds(); del self.node.children[a:b]; self.document.touch()

class Project(View):
    tracks, tempo = property(lambda self: [Track(self.document, n) for n in self._chunks("TRACK")]), property(lambda self: _opt_float(self.raw("TEMPO")))
    master, markers = property(lambda self: MasterTrack(self.document, self.node)), property(lambda self: self._lines("MARKER"))

class Track(View):
    context = "track"
    guid = property(lambda self: self.node.attrs[0] if self.node.attrs else self.raw("TRACKID"))
    name = property(lambda self: self.raw("NAME", 0, ""), lambda self, v: self.set_raw("NAME", 0, v))
    volume = property(lambda self: float(self.raw("VOLPAN", 0, "1")), lambda self, v: self._set_or_init("VOLPAN", 0, v, [str(v), "0", "-1", "-1", "1"]))
    pan = property(lambda self: float(self.raw("VOLPAN", 1, "0")), lambda self, v: self._set_or_init("VOLPAN", 1, v, ["1", str(v), "-1", "-1", "1"]))
    muted = property(lambda self: self.raw("MUTESOLO", 0, "0") != "0", lambda self, v: self._set_or_init("MUTESOLO", 0, str(int(bool(v))), [str(int(bool(v))), "0", "0"]))
    items = property(lambda self: [Item(self.document, n) for n in self._chunks("ITEM")])
    fx_chain = property(lambda self: FXChain(self.document, n[0]) if (n := self._chunks("FXCHAIN")) else None)
    receives, hardware_outputs = property(lambda self: self._lines("AUXRECV")), property(lambda self: self._lines("HWOUT"))

class MasterTrack(View): fx_chain = property(lambda self: FXChain(self.document, n[0]) if (n := self._chunks("MASTERFXLIST")) else None)

class Item(View):
    context, guid = "item", property(lambda self: self.raw("IGUID"))
    position = property(lambda self: _opt_float(self.raw("POSITION")), lambda self, v: self.set_raw("POSITION", 0, v))
    length = property(lambda self: _opt_float(self.raw("LENGTH")), lambda self, v: self.set_raw("LENGTH", 0, v))
    @property
    def takes(self) -> list[Take]:
        marks = [c for c in self.children if isinstance(c, Line) and c.key == "TAKE"]
        return [Take(self.document, self.node, a, b, ranged=True, first=i == 0) for i, (a, b) in enumerate(zip([None] + marks, marks + [None]))]

class Take(View):
    context = "take"
    def __init__(self, *args, first=False, **kwargs): super().__init__(*args, **kwargs); self.first = first
    def remove(self): raise ValueError("Take removal requires a host operation; implicit item fields must be preserved")
    _meta = lambda self, key, index: schema.field_meta("item", key, index) if self.first else (schema.field_meta("item", key, index) if (f := schema.field_meta("take", key, index)) is None and key in _TAKE_ALLOWED_TOKENS else f)
    fields = lambda self: (v for v in super(Take, self).fields() if not self.first or v.token in _TAKE_ALLOWED_TOKENS)
    name = property(lambda self: self.raw("NAME", 0, ""), lambda self, v: self.set_raw("NAME", 0, v))
    guid = property(lambda self: self.raw("GUID"))
    selected = property(lambda self: "SEL" in self._start.values if not self.first else not any(isinstance(c, Line) and c.key == "TAKE" and "SEL" in c.values for c in self.node.children))
    source = property(lambda self: source_view(self.document, n[0]) if (n := self._chunks("SOURCE")) else None)
    fx_chain = property(lambda self: FXChain(self.document, n[0]) if (n := self._chunks("TAKEFX")) else None)

class FXChain(View):
    context = "fx"
    get_fxs = lambda self: [FX(self.document, self.node, ch[s], ch[e] if (e := next((j + 1 for j in range(s, lim) if isinstance(ch[j], Line) and ch[j].key == "WAK"), lim)) < len(ch) else None, ranged=True) for ch in (self.children,) for starts in ([i for i, c in enumerate(ch) if isinstance(c, Line) and c.key == "BYPASS"],) for idx, s in enumerate(starts) for lim in (starts[idx + 1] if idx + 1 < len(starts) else len(ch),)]
    fxs = property(get_fxs)

class FX(View):
    context, guid = "fx", property(lambda self: self.raw("FXID"))
    plugin = property(lambda self: next((c for c in self.children if isinstance(c, Element) and c.tag not in {"PARMENV", "PROGRAMENV"}), None))
    wet = property(lambda self: float(self.raw("WET", 0, "1")), lambda self, v: self.set_raw("WET", 0, v))
    bypass_state = property(lambda self: self.raw("BYPASS", 0, "0") != "0", lambda self, v: self._set_or_init("BYPASS", 0, str(int(bool(v))), [str(int(bool(v))), "0", "0"]))

class Envelope(View):
    context, points = "envelope", property(lambda self: [[FieldValue("PT", i, v, self._meta("PT", i), self.node.tag) for i, v in enumerate(ln.values, 1)] for ln in self._lines("PT")])

class Source(View):
    context = "source"
    type, file_path = property(lambda self: self.node.attrs[0] if self.node.attrs else None), property(lambda self: self.raw("FILE"))
    sources = property(lambda self: [source_view(self.document, n) for n in self._chunks("SOURCE")])

class MidiSource(Source):
    events = property(lambda self: [c for c in self.children if isinstance(c, Line) and c.key in {"E", "e", "Em", "em"}])
    sysex = property(lambda self: [c for c in self.children if isinstance(c, Element) and c.tag in {"X", "x"}])

source_view = lambda document, node: (MidiSource if node.attrs and node.attrs[0] == "MIDI" else Source)(document, node)
