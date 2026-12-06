from __future__ import annotations
import math
from rac.rpp import Document
from rac.rpp.parser import Element, Line

class ExpectError(AssertionError): pass

def _fin(val, name: str, *, lo: float | None = None) -> float:
    if isinstance(val, bool) or not isinstance(val, (int, float)) or not math.isfinite(fv := float(val)): raise ValueError(f"{name} must be a finite number, got {val!r}")
    if lo is not None and fv < lo: raise ValueError(f"{name} must be >= {lo}, got {fv}")
    return fv

def _nni(val, name: str) -> int:
    if isinstance(val, bool) or not isinstance(val, int) or val < 0: raise ValueError(f"{name} must be a nonnegative integer, got {val!r}")
    return val

def _tok_f(line: Line, idx: int, ctx: str, key: str) -> float:
    if len(line.values) <= idx: raise ExpectError(f"{ctx}.{key}[{idx + 1}] missing (only {len(line.values)} values)")
    try: val = float(line.values[idx])
    except ValueError as exc: raise ExpectError(f"{ctx}.{key}[{idx + 1}] is not numeric: {line.values[idx]!r}") from exc
    if not math.isfinite(val): raise ExpectError(f"{ctx}.{key}[{idx + 1}] is non-finite: {line.values[idx]!r}")
    return val

class TrackExpect:
    def __init__(self, el: Element, ctx: str): self.el, self.ctx = el, ctx
    def _line(self, key: str) -> Line:
        if (ln := self.el.find_line(key)) is None: raise ExpectError(f"{self.ctx}: missing line {key}")
        return ln
    def name(self, expected: str) -> "TrackExpect":
        if not isinstance(expected, str): raise TypeError("expected track name must be str")
        if (ac := self._line("NAME").values[0] if self._line("NAME").values else "") != expected: raise ExpectError(f"{self.ctx}.NAME: expect {expected!r}, got {ac!r}")
        return self
    def volume(self, linear: float, tol: float = 1e-6) -> "TrackExpect":
        t, tl, ac = _fin(linear, "linear", lo=0.0), _fin(tol, "tol", lo=0.0), _tok_f(self._line("VOLPAN"), 0, self.ctx, "VOLPAN")
        if abs(ac - t) > tl: raise ExpectError(f"{self.ctx}.VOLPAN[1]: expect {t}, got {ac}")
        return self
    def volume_db(self, db: float, tol: float = 0.01) -> "TrackExpect":
        t, tl, ac = _fin(db, "db"), _fin(tol, "tol", lo=0.0), 20 * math.log10(max(_tok_f(self._line("VOLPAN"), 0, self.ctx, "VOLPAN"), 1e-10))
        if abs(ac - t) > tl: raise ExpectError(f"{self.ctx}.VOLPAN[1]: expect {t}dB±{tl}, got {ac:.2f}dB")
        return self
    def pan(self, pan: float, tol: float = 1e-6) -> "TrackExpect":
        t, tl, ac = _fin(pan, "pan"), _fin(tol, "tol", lo=0.0), _tok_f(self._line("VOLPAN"), 1, self.ctx, "VOLPAN")
        if abs(ac - t) > tl: raise ExpectError(f"{self.ctx}.VOLPAN[2]: expect {t}, got {ac}")
        return self
    def item_count(self, n: int) -> "TrackExpect":
        if (ac := len(self.el.find_chunks("ITEM"))) != (w := _nni(n, "item_count")): raise ExpectError(f"{self.ctx}: expect {w} items, got {ac}")
        return self

class Expect:
    def __init__(self, doc: Document): self.doc = doc
    def track_count(self, n: int) -> "Expect":
        if (ac := len(self.doc.tracks())) != (w := _nni(n, "track_count")): raise ExpectError(f"track_count: expect {w}, got {ac}")
        return self
    def track(self, idx: int) -> TrackExpect:
        if isinstance(idx, bool) or not isinstance(idx, int) or idx < 0: raise ExpectError(f"track[{idx}] invalid index (must be integer >= 0)")
        if idx >= len(tracks := self.doc.tracks()): raise ExpectError(f"track[{idx}] not exist (only {len(tracks)} tracks)")
        return TrackExpect(tracks[idx], f"track[{idx}]")
    def has_marker(self, name: str | None = None, pos: float | None = None, tol: float = 1e-6) -> "Expect":
        tp, tl = (_fin(pos, "pos", lo=0.0) if pos is not None else None), _fin(tol, "tol", lo=0.0)
        for m in self.doc.markers():
            if name is not None and (len(m.values) < 3 or m.values[2] != name): continue
            if tp is not None:
                try: mp = float(m.values[1]) if len(m.values) >= 2 else math.nan
                except ValueError: continue
                if not math.isfinite(mp) or abs(mp - tp) > tl: continue
            return self
        raise ExpectError(f"marker not found: name={name!r} pos={pos}")
    def marker_count(self, n: int) -> "Expect":
        if (ac := len(self.doc.markers())) != (w := _nni(n, "marker_count")): raise ExpectError(f"marker_count: expect {w}, got {ac}")
        return self
    def line_value(self, section_chunk: Element | None, key: str, index: int, expected: str) -> "Expect":
        if section_chunk is None: raise ExpectError("section_chunk is None")
        if isinstance(index, bool) or not isinstance(index, int) or index < 1: raise ExpectError(f"{key}[{index}] invalid 1-based index")
        if (ln := section_chunk.find_line(key)) is None or len(ln.values) <= index - 1: raise ExpectError(f"{key}[{index}] not found")
        if ln.values[index - 1] != expected: raise ExpectError(f"{key}[{index}]: expect {expected!r}, got {ln.values[index - 1]!r}")
        return self

expect = lambda doc: Expect(doc)
