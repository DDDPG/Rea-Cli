from __future__ import annotations

import math

from rac.rpp import Document
from rac.rpp.parser import Element, Line


class ExpectError(AssertionError):
    pass


def _finite(val, name: str, *, min_val: float | None = None) -> float:
    if isinstance(val, bool) or not isinstance(val, (int, float)) or not math.isfinite(float(val)):
        raise ValueError(f"{name} must be a finite number, got {val!r}")
    fv = float(val)
    if min_val is not None and fv < min_val:
        raise ValueError(f"{name} must be >= {min_val}, got {fv}")
    return fv


def _nonneg_int(val, name: str) -> int:
    if isinstance(val, bool) or not isinstance(val, int) or val < 0:
        raise ValueError(f"{name} must be a nonnegative integer, got {val!r}")
    return val


def _approx(a: float, b: float, tol: float) -> bool:
    fa = _finite(a, "actual")
    fb = _finite(b, "expected")
    ft = _finite(tol, "tol", min_val=0.0)
    return abs(fa - fb) <= ft


def _parse_token_float(line: Line, idx: int, ctx: str, key: str) -> float:
    if len(line.values) <= idx:
        raise ExpectError(f"{ctx}.{key}[{idx + 1}] missing (only {len(line.values)} values)")
    try:
        val = float(line.values[idx])
    except ValueError as exc:
        raise ExpectError(f"{ctx}.{key}[{idx + 1}] is not numeric: {line.values[idx]!r}") from exc
    if not math.isfinite(val):
        raise ExpectError(f"{ctx}.{key}[{idx + 1}] is non-finite: {line.values[idx]!r}")
    return val


class TrackExpect:
    def __init__(self, el: Element, ctx: str):
        self.el = el
        self.ctx = ctx

    def _line(self, key: str) -> Line:
        line = self.el.find_line(key)
        if line is None:
            raise ExpectError(f"{self.ctx}: missing line {key}")
        return line

    def name(self, expected: str) -> "TrackExpect":
        if not isinstance(expected, str):
            raise TypeError("expected track name must be str")
        line = self._line("NAME")
        actual = line.values[0] if line.values else ""
        if actual != expected:
            raise ExpectError(f"{self.ctx}.NAME: expect {expected!r}, got {actual!r}")
        return self

    def volume(self, linear: float, tol: float = 1e-6) -> "TrackExpect":
        target = _finite(linear, "linear", min_val=0.0)
        tolerance = _finite(tol, "tol", min_val=0.0)
        actual = _parse_token_float(self._line("VOLPAN"), 0, self.ctx, "VOLPAN")
        if not _approx(actual, target, tolerance):
            raise ExpectError(f"{self.ctx}.VOLPAN[1]: expect {target}, got {actual}")
        return self

    def volume_db(self, db: float, tol: float = 0.01) -> "TrackExpect":
        target = _finite(db, "db")
        tolerance = _finite(tol, "tol", min_val=0.0)
        actual = _parse_token_float(self._line("VOLPAN"), 0, self.ctx, "VOLPAN")
        actual_db = 20 * math.log10(max(actual, 1e-10))
        if abs(actual_db - target) > tolerance:
            raise ExpectError(f"{self.ctx}.VOLPAN[1]: expect {target}dB±{tolerance}, got {actual_db:.2f}dB")
        return self

    def pan(self, pan: float, tol: float = 1e-6) -> "TrackExpect":
        target = _finite(pan, "pan")
        tolerance = _finite(tol, "tol", min_val=0.0)
        actual = _parse_token_float(self._line("VOLPAN"), 1, self.ctx, "VOLPAN")
        if not _approx(actual, target, tolerance):
            raise ExpectError(f"{self.ctx}.VOLPAN[2]: expect {target}, got {actual}")
        return self

    def item_count(self, n: int) -> "TrackExpect":
        want = _nonneg_int(n, "item_count")
        actual = len(self.el.find_chunks("ITEM"))
        if actual != want:
            raise ExpectError(f"{self.ctx}: expect {want} items, got {actual}")
        return self


class Expect:
    def __init__(self, doc: Document):
        self.doc = doc

    def track_count(self, n: int) -> "Expect":
        want = _nonneg_int(n, "track_count")
        actual = len(self.doc.tracks())
        if actual != want:
            raise ExpectError(f"track_count: expect {want}, got {actual}")
        return self

    def track(self, idx: int) -> TrackExpect:
        if isinstance(idx, bool) or not isinstance(idx, int) or idx < 0:
            raise ExpectError(f"track[{idx}] invalid index (must be integer >= 0)")
        tracks = self.doc.tracks()
        if idx >= len(tracks):
            raise ExpectError(f"track[{idx}] not exist (only {len(tracks)} tracks)")
        return TrackExpect(tracks[idx], f"track[{idx}]")

    def has_marker(
        self,
        name: str | None = None,
        pos: float | None = None,
        tol: float = 1e-6,
    ) -> "Expect":
        target_pos = _finite(pos, "pos", min_val=0.0) if pos is not None else None
        tolerance = _finite(tol, "tol", min_val=0.0)
        for m in self.doc.markers():
            if name is not None and (len(m.values) < 3 or m.values[2] != name):
                continue
            if target_pos is not None:
                if len(m.values) < 2:
                    continue
                try:
                    m_pos = float(m.values[1])
                except ValueError:
                    continue
                if not math.isfinite(m_pos) or abs(m_pos - target_pos) > tolerance:
                    continue
            return self
        raise ExpectError(f"marker not found: name={name!r} pos={pos}")

    def marker_count(self, n: int) -> "Expect":
        want = _nonneg_int(n, "marker_count")
        actual = len(self.doc.markers())
        if actual != want:
            raise ExpectError(f"marker_count: expect {want}, got {actual}")
        return self

    def line_value(
        self,
        section_chunk: Element | None,
        key: str,
        index: int,
        expected: str,
    ) -> "Expect":
        if section_chunk is None:
            raise ExpectError("section_chunk is None")
        if isinstance(index, bool) or not isinstance(index, int) or index < 1:
            raise ExpectError(f"{key}[{index}] invalid 1-based index")
        line = section_chunk.find_line(key)
        if line is None or len(line.values) <= index - 1:
            raise ExpectError(f"{key}[{index}] not found")
        if line.values[index - 1] != expected:
            raise ExpectError(f"{key}[{index}]: expect {expected!r}, got {line.values[index - 1]!r}")
        return self


def expect(doc: Document) -> Expect:
    return Expect(doc)
