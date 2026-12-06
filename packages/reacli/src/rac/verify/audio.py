from __future__ import annotations

import array
import math
import struct
import sys
import wave
from pathlib import Path


MAX_AUDIO_DECODE_BYTES = 256 * 1024 * 1024


class AudioExpectError(AssertionError):
    pass


def _check_num(val, name: str, *, min_val: float | None = None) -> float:
    if isinstance(val, bool) or not isinstance(val, (int, float)) or not math.isfinite(float(val)):
        raise ValueError(f"{name} must be a finite number, got {val!r}")
    fv = float(val)
    if min_val is not None and fv < min_val:
        raise ValueError(f"{name} must be >= {min_val}, got {fv}")
    return fv


def _decode_s16(pcm: bytes) -> array.array:
    arr = array.array("h")
    usable = len(pcm) - (len(pcm) % 2)
    arr.frombytes(pcm[:usable])
    if sys.byteorder != "little":
        arr.byteswap()
    return arr


def _pcm_rms(pcm: bytes) -> int:
    arr = _decode_s16(pcm)
    if not arr:
        return 0
    total = sum(x * x for x in arr)
    return int(math.isqrt(total // len(arr)))


def _pcm_peak(pcm: bytes) -> int:
    arr = _decode_s16(pcm)
    if not arr:
        return 0
    return max(abs(min(arr)), abs(max(arr)))


def _to_s16_bytes(raw: bytes, sw: int) -> bytes:
    if sw == 2:
        return raw[: len(raw) - (len(raw) % 2)]
    if sw == 3:
        n = len(raw) // 3
        out = bytearray(n * 2)
        out[0::2] = raw[1 : n * 3 : 3]
        out[1::2] = raw[2 : n * 3 : 3]
        return bytes(out)
    if sw == 4:
        n = len(raw) // 4
        out = bytearray(n * 2)
        out[0::2] = raw[2 : n * 4 : 4]
        out[1::2] = raw[3 : n * 4 : 4]
        return bytes(out)
    raise AudioExpectError(f"unsupported sampwidth {sw} (expect 16/24/32bit)")


def _split_strongest_channel(pcm_s16: bytes, nch: int) -> bytes:
    if nch == 1:
        return pcm_s16
    if nch > 16 or nch < 1:
        raise AudioExpectError(f"unsupported channels {nch}")
    arr = _decode_s16(pcm_s16)
    usable = len(arr) - (len(arr) % nch)
    if usable == 0:
        return b""
    best_ch = None
    best_energy = -1
    frames = usable // nch
    for ch in range(nch):
        chan = arr[ch:usable:nch]
        energy = sum(x * x for x in chan)
        if energy > best_energy:
            best_energy = energy
            best_ch = chan
    assert best_ch is not None
    if sys.byteorder != "little":
        best_ch = array.array("h", best_ch)
        best_ch.byteswap()
    return best_ch[:frames].tobytes()


def _read_mono(path: str | Path) -> tuple[bytes, int, int]:
    try:
        with wave.open(str(path), "rb") as w:
            nch, sw, sr, frames = w.getnchannels(), w.getsampwidth(), w.getframerate(), w.getnframes()
            if sr <= 0:
                raise AudioExpectError(f"invalid sample rate {sr}")
            if nch < 1:
                raise AudioExpectError(f"unsupported channels {nch}")
            if frames < 0:
                raise AudioExpectError(f"invalid frame count {frames}")
            if frames * nch * sw > MAX_AUDIO_DECODE_BYTES:
                raise AudioExpectError(
                    f"decoded audio exceeds the {MAX_AUDIO_DECODE_BYTES} byte safety limit"
                )
            raw = w.readframes(frames)
    except AudioExpectError:
        raise
    except (wave.Error, EOFError, OSError, struct.error) as exc:
        raise AudioExpectError(f"invalid wav file {path}: {exc}") from exc
    s16 = _to_s16_bytes(raw, sw)
    mono = _split_strongest_channel(s16, nch)
    actual_frames = len(mono) // 2
    return mono, sr, actual_frames


def _goertzel(pcm: bytes, sr: int, target: float) -> float:
    arr = _decode_s16(pcm)
    n = len(arr)
    if n == 0 or sr <= 0:
        return 0.0
    k = int(0.5 + n * target / sr)
    if k <= 0 or k >= n // 2 + 1:
        return 0.0
    w = 2 * math.pi * k / n
    coeff = 2 * math.cos(w)
    s0 = s1 = s2 = 0.0
    for sample in arr:
        v = sample / 32768.0
        s0 = v + coeff * s1 - s2
        s2 = s1
        s1 = s0
    power = max(0.0, s1 * s1 + s2 * s2 - coeff * s1 * s2)
    return math.sqrt(power) / n


class AudioExpect:
    def __init__(self, path: str | Path):
        self.path = Path(path).expanduser()
        if not self.path.is_file():
            raise AudioExpectError(f"audio not found: {path}")
        self.pcm, self.sr, self.frames = _read_mono(self.path)
        self._rms: float | None = None

    @property
    def rms(self) -> float:
        if self._rms is None:
            self._rms = _pcm_rms(self.pcm) / 32768.0
        return self._rms

    def duration(self, seconds: float, tol: float = 0.1) -> "AudioExpect":
        target = _check_num(seconds, "seconds", min_val=0.0)
        tolerance = _check_num(tol, "tol", min_val=0.0)
        actual = self.frames / self.sr
        if abs(actual - target) > tolerance:
            raise AudioExpectError(f"duration: expect {target}s±{tolerance}, got {actual:.3f}s")
        return self

    def not_silent(self, rms_floor: float = 0.001) -> "AudioExpect":
        floor = _check_num(rms_floor, "rms_floor", min_val=0.0)
        if self.rms < floor:
            raise AudioExpectError(f"silent: rms {self.rms:.6f} < {floor}")
        return self

    def rms_above(self, floor: float) -> "AudioExpect":
        fval = _check_num(floor, "floor", min_val=0.0)
        if self.rms < fval:
            raise AudioExpectError(f"rms {self.rms:.4f} < {fval}")
        return self

    def rms_below(self, ceil: float) -> "AudioExpect":
        cval = _check_num(ceil, "ceil", min_val=0.0)
        if self.rms > cval:
            raise AudioExpectError(f"rms {self.rms:.4f} > {cval}")
        return self

    def dominant_freq(self, freq: float, tol: float = 10.0) -> "AudioExpect":
        target = _check_num(freq, "freq", min_val=1.0)
        tolerance = _check_num(tol, "tol", min_val=0.0)
        arr = _decode_s16(self.pcm)
        n = len(arr)
        if n < 2:
            raise AudioExpectError("empty audio")
        step = max(1, self.sr // 8000)
        win = min(n, max(self.sr // 20, step * 4))
        best_rms, best_off = -1, 0
        for w_off in range(0, n - win + 1, max(1, win)):
            r = _pcm_rms(self.pcm[2 * w_off : 2 * (w_off + win)])
            if r > best_rms:
                best_rms, best_off = r, w_off
        crossings = 0
        prev = arr[best_off]
        count = 0
        end_idx = min(n, best_off + win)
        for i in range(best_off + step, end_idx, step):
            v = arr[i]
            if (prev < 0) != (v < 0):
                crossings += 1
            prev = v
            count += 1
        dur = count * step / self.sr
        if crossings == 0 or dur <= 0:
            raise AudioExpectError("no zero crossings (DC/silent?)")
        est = crossings / (2 * dur)

        def refine(center: float) -> tuple[float, float]:
            bf, be = center, 0.0
            lo = max(1, int(center * 0.9))
            hi = min(int(self.sr * 0.49), int(center * 1.1) + 2)
            for k in range(lo, max(lo + 1, hi + 1)):
                e = _goertzel(self.pcm, self.sr, float(k))
                if e > be:
                    bf, be = float(k), e
            return bf, be

        best_f, best_e = est, 0.0
        for cand in {est, est / 2, est / 3, est / 4}:
            if cand < 20:
                continue
            f_c, e_c = refine(cand)
            if e_c > best_e:
                best_f, best_e = f_c, e_c
        if abs(best_f - target) > tolerance:
            raise AudioExpectError(
                f"dominant_freq: expect {target}Hz±{tolerance}, got {best_f:.1f}Hz (zcr est {est:.1f})"
            )
        return self

    def no_clipping(self, peak: float = 0.99) -> "AudioExpect":
        limit = _check_num(peak, "peak", min_val=0.0)
        mx = _pcm_peak(self.pcm) / 32768.0
        if mx >= limit:
            raise AudioExpectError(f"clipping: peak {mx:.4f} >= {limit}")
        return self

    def lufs(self, target: float, tol: float = 1.5) -> "AudioExpect":
        tgt = _check_num(target, "target")
        tolerance = _check_num(tol, "tol", min_val=0.0)
        measured = measure_lufs(self.pcm, self.sr)
        if abs(measured - tgt) > tolerance:
            raise AudioExpectError(f"lufs: expect {tgt}±{tolerance}, got {measured:.2f}")
        return self


def _biquad_coeffs(kind: str, sr: int):
    if isinstance(sr, bool) or not isinstance(sr, int) or sr <= 0:
        raise AudioExpectError(f"invalid sample rate {sr}")
    if kind == "shelf":
        G, Q = 3.99984385397, 0.7071752369554193
        fc = 1681.974450955533
    else:
        G, Q = -0.691, 0.5003270373253953
        fc = 38.13547087602444
    if fc >= 0.49 * sr:
        return 1.0, 0.0, 0.0, 0.0, 0.0
    K = math.tan(math.pi * fc / sr)
    Vh = 10 ** (G / 20)
    Vb = Vh ** 0.499666774155
    a0 = 1 + K / Q + K * K
    if kind == "shelf":
        b0 = (Vh + Vb * K / Q + K * K) / a0
        b1 = 2 * (K * K - Vh) / a0
        b2 = (Vh - Vb * K / Q + K * K) / a0
    else:
        b0 = 1 / a0
        b1 = -2 / a0
        b2 = 1 / a0
    a1 = 2 * (K * K - 1) / a0
    a2 = (1 - K / Q + K * K) / a0
    return b0, b1, b2, a1, a2


def _apply_biquad(samples: list[float], c) -> list[float]:
    b0, b1, b2, a1, a2 = c
    out = []
    x1 = x2 = y1 = y2 = 0.0
    for x in samples:
        y = b0 * x + b1 * x1 + b2 * x2 - a1 * y1 - a2 * y2
        x2, x1 = x1, x
        y2, y1 = y1, y
        out.append(y)
    return out


def measure_lufs(pcm: bytes, sr: int) -> float:
    if isinstance(sr, bool) or not isinstance(sr, int) or sr <= 0:
        raise AudioExpectError(f"invalid sample rate {sr}")
    arr = _decode_s16(pcm)
    n = len(arr)
    if n == 0:
        return -150.0
    max_samples = sr * 30
    if n > max_samples:
        arr = arr[:max_samples]
        n = max_samples
    samples = [v / 32768.0 for v in arr]
    samples = _apply_biquad(samples, _biquad_coeffs("shelf", sr))
    samples = _apply_biquad(samples, _biquad_coeffs("hp", sr))
    block = min(n, max(1, int(sr * 0.4)))
    energies = []
    for i in range(0, n - block + 1, block):
        e = sum(v * v for v in samples[i : i + block]) / block
        loud = -0.691 + 10 * math.log10(max(e, 1e-12))
        if loud > -70:
            energies.append(e)
    if not energies:
        return -150.0
    mean_e = sum(energies) / len(energies)
    return -0.691 + 10 * math.log10(max(mean_e, 1e-12))


def expect_audio(path: str | Path) -> AudioExpect:
    return AudioExpect(path)
