from __future__ import annotations
import array, math, struct, sys, wave
from pathlib import Path

MAX_AUDIO_DECODE_BYTES = 256 * 1024 * 1024
class AudioExpectError(AssertionError): pass

def _check_num(val, name: str, *, min_val: float | None = None) -> float:
    if isinstance(val, bool) or not isinstance(val, (int, float)) or not math.isfinite(fv := float(val)): raise ValueError(f"{name} must be a finite number, got {val!r}")
    if min_val is not None and fv < min_val: raise ValueError(f"{name} must be >= {min_val}, got {fv}")
    return fv

def _decode_s16(pcm: bytes) -> array.array:
    arr = array.array("h"); arr.frombytes(pcm[: len(pcm) - (len(pcm) % 2)])
    if sys.byteorder != "little": arr.byteswap()
    return arr

_pcm_rms = lambda pcm: int(math.isqrt(sum(x * x for x in a) // len(a))) if (a := _decode_s16(pcm)) else 0
_pcm_peak = lambda pcm: max(abs(min(a)), abs(max(a))) if (a := _decode_s16(pcm)) else 0

def _to_s16_bytes(raw: bytes, sw: int) -> bytes:
    if sw == 2: return raw[: len(raw) - (len(raw) % 2)]
    if sw in (3, 4):
        n, hi = len(raw) // sw, sw - 2; out = bytearray(n * 2); out[0::2], out[1::2] = raw[hi : n * sw : sw], raw[hi + 1 : n * sw : sw]; return bytes(out)
    raise AudioExpectError(f"unsupported sampwidth {sw} (expect 16/24/32bit)")

def _split_strongest_channel(pcm_s16: bytes, nch: int) -> bytes:
    if nch == 1: return pcm_s16
    if nch > 16 or nch < 1: raise AudioExpectError(f"unsupported channels {nch}")
    arr = _decode_s16(pcm_s16)
    if (usable := len(arr) - (len(arr) % nch)) == 0: return b""
    best = max((arr[ch:usable:nch] for ch in range(nch)), key=lambda c: sum(x * x for x in c))
    if sys.byteorder != "little": best = array.array("h", best); best.byteswap()
    return best[: usable // nch].tobytes()

def _read_mono(path: str | Path) -> tuple[bytes, int, int]:
    try:
        with wave.open(str(path), "rb") as w:
            nch, sw, sr, frames = w.getnchannels(), w.getsampwidth(), w.getframerate(), w.getnframes()
            if sr <= 0 or nch < 1 or frames < 0: raise AudioExpectError(f"invalid wav header sr={sr} ch={nch} frames={frames}")
            if frames * nch * sw > MAX_AUDIO_DECODE_BYTES: raise AudioExpectError(f"decoded audio exceeds the {MAX_AUDIO_DECODE_BYTES} byte safety limit")
            raw = w.readframes(frames)
    except AudioExpectError: raise
    except (wave.Error, EOFError, OSError, struct.error) as exc: raise AudioExpectError(f"invalid wav file {path}: {exc}") from exc
    mono = _split_strongest_channel(_to_s16_bytes(raw, sw), nch); return mono, sr, len(mono) // 2

def _goertzel(pcm: bytes, sr: int, target: float) -> float:
    arr = _decode_s16(pcm); n = len(arr)
    if n == 0 or sr <= 0 or not (0 < (k := int(0.5 + n * target / sr)) < n // 2 + 1): return 0.0
    coeff, s1, s2 = 2 * math.cos(2 * math.pi * k / n), 0.0, 0.0
    for s in arr: s0 = s / 32768.0 + coeff * s1 - s2; s2, s1 = s1, s0
    return math.sqrt(max(0.0, s1 * s1 + s2 * s2 - coeff * s1 * s2)) / n

class AudioExpect:
    def __init__(self, path: str | Path):
        self.path = Path(path).expanduser()
        if not self.path.is_file(): raise AudioExpectError(f"audio not found: {path}")
        self.pcm, self.sr, self.frames = _read_mono(self.path); self._rms: float | None = None
    @property
    def rms(self) -> float:
        if self._rms is None: self._rms = _pcm_rms(self.pcm) / 32768.0
        return self._rms
    def duration(self, seconds: float, tol: float = 0.1) -> "AudioExpect":
        t, tl, ac = _check_num(seconds, "seconds", min_val=0.0), _check_num(tol, "tol", min_val=0.0), self.frames / self.sr
        if abs(ac - t) > tl: raise AudioExpectError(f"duration: expect {t}s±{tl}, got {ac:.3f}s")
        return self
    def not_silent(self, rms_floor: float = 0.001) -> "AudioExpect":
        if self.rms < (fl := _check_num(rms_floor, "rms_floor", min_val=0.0)): raise AudioExpectError(f"silent: rms {self.rms:.6f} < {fl}")
        return self
    def rms_above(self, floor: float) -> "AudioExpect":
        if self.rms < (fl := _check_num(floor, "floor", min_val=0.0)): raise AudioExpectError(f"rms {self.rms:.4f} < {fl}")
        return self
    def rms_below(self, ceil: float) -> "AudioExpect":
        if self.rms > (cl := _check_num(ceil, "ceil", min_val=0.0)): raise AudioExpectError(f"rms {self.rms:.4f} > {cl}")
        return self
    def no_clipping(self, peak: float = 0.99) -> "AudioExpect":
        if (mx := _pcm_peak(self.pcm) / 32768.0) >= (lim := _check_num(peak, "peak", min_val=0.0)): raise AudioExpectError(f"clipping: peak {mx:.4f} >= {lim}")
        return self
    def lufs(self, target: float, tol: float = 1.5) -> "AudioExpect":
        t, tl, m = _check_num(target, "target"), _check_num(tol, "tol", min_val=0.0), measure_lufs(self.pcm, self.sr)
        if abs(m - t) > tl: raise AudioExpectError(f"lufs: expect {t}±{tl}, got {m:.2f}")
        return self
    def dominant_freq(self, freq: float, tol: float = 10.0) -> "AudioExpect":
        t, tl = _check_num(freq, "freq", min_val=1.0), _check_num(tol, "tol", min_val=0.0); arr = _decode_s16(self.pcm); n = len(arr)
        if n < 2: raise AudioExpectError("empty audio")
        step = max(1, self.sr // 8000); win = min(n, max(self.sr // 20, step * 4))
        bo = max(range(0, n - win + 1, max(1, win)), key=lambda w: _pcm_rms(self.pcm[2 * w : 2 * (w + win)]))
        cr = sum(1 for i in range(bo + step, min(n, bo + win), step) if (arr[i - step] < 0) != (arr[i] < 0))
        dur = ((min(n, bo + win) - bo - 1) // step) * step / self.sr
        if cr == 0 or dur <= 0: raise AudioExpectError("no zero crossings (DC/silent?)")
        est = cr / (2 * dur); bf, be = est, 0.0
        for cand in {est, est / 2, est / 3, est / 4}:
            if cand >= 20:
                lo, hi = max(1, int(cand * 0.9)), min(int(self.sr * 0.49), int(cand * 1.1) + 2)
                fc = max(range(lo, max(lo + 1, hi + 1)), key=lambda k: _goertzel(self.pcm, self.sr, float(k)))
                if (ec := _goertzel(self.pcm, self.sr, float(fc))) > be: bf, be = float(fc), ec
        if abs(bf - t) > tl: raise AudioExpectError(f"dominant_freq: expect {t}Hz±{tl}, got {bf:.1f}Hz (zcr est {est:.1f})")
        return self

def _biquad_coeffs(kind: str, sr: int) -> tuple[float, float, float, float, float]:
    G, Q, fc = (3.99984385397, 0.7071752369554193, 1681.974450955533) if kind == "shelf" else (-0.691, 0.5003270373253953, 38.13547087602444)
    if fc >= 0.49 * sr: return (1.0, 0.0, 0.0, 0.0, 0.0)
    K, Vh = math.tan(math.pi * fc / sr), 10 ** (G / 20); Vb, a0 = Vh ** 0.499666774155, 1 + K / Q + K * K
    b0, b1, b2 = ((Vh + Vb * K / Q + K * K) / a0, 2 * (K * K - Vh) / a0, (Vh - Vb * K / Q + K * K) / a0) if kind == "shelf" else (1 / a0, -2 / a0, 1 / a0)
    return (b0, b1, b2, 2 * (K * K - 1) / a0, (1 - K / Q + K * K) / a0)

def _biquad(samples: list[float], kind: str, sr: int) -> list[float]:
    b0, b1, b2, a1, a2 = _biquad_coeffs(kind, sr)
    if (b0, b1, b2, a1, a2) == (1.0, 0.0, 0.0, 0.0, 0.0): return samples
    out, x1, x2, y1, y2 = [], 0.0, 0.0, 0.0, 0.0
    for x in samples: y = b0 * x + b1 * x1 + b2 * x2 - a1 * y1 - a2 * y2; x2, x1, y2, y1 = x1, x, y1, y; out.append(y)
    return out

def measure_lufs(pcm: bytes, sr: int) -> float:
    if isinstance(sr, bool) or not isinstance(sr, int) or sr <= 0: raise AudioExpectError(f"invalid sample rate {sr}")
    if not (arr := _decode_s16(pcm)[: sr * 30]): return -150.0
    samples = _biquad(_biquad([v / 32768.0 for v in arr], "shelf", sr), "hp", sr); n, block = len(samples), min(len(samples), max(1, int(sr * 0.4)))
    en = [e for i in range(0, n - block + 1, block) if -0.691 + 10 * math.log10(max((e := sum(v * v for v in samples[i : i + block]) / block), 1e-12)) > -70]
    return -150.0 if not en else -0.691 + 10 * math.log10(max(sum(en) / len(en), 1e-12))

expect_audio = lambda path: AudioExpect(path)
