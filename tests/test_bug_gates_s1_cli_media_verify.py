from __future__ import annotations

import importlib.util
import json
import math
import struct
import subprocess
import sys
import wave
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pytest
import soundfile as sf

from rac.__main__ import main as cli_main
from rac.media import MediaError, _resolve, import_audio, read_source, render
from rac.rpp import parse
from rac.runner.runner import Proof
from rac.verify import expect, expect_audio, is_noop_sequence, proof_check
from rac.verify.audio import AudioExpectError, _biquad_coeffs, measure_lufs
from rac.verify.expect import ExpectError
from rac.verify.proof_check import ProofCheckError
from rac.verify.semantics import semantic_diff

ROOT = Path(__file__).resolve().parents[1]


def _gate(bug_id: str, condition: bool, reason: str, hint: str) -> None:
    if not condition:
        pytest.fail(f"[{bug_id}] Gate failed: {reason} | Hint: {hint}")


def _write_sine_wav(path: Path, sr: int = 8000, duration_s: float = 0.2, freq: float = 440.0, amp: float = 0.5) -> None:
    n = max(1, int(sr * duration_s))
    pcm = b"".join(struct.pack("<h", int(amp * 32767 * math.sin(2 * math.pi * freq * i / sr))) for i in range(n))
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(pcm)


def test_b069_to_b072_cli_contracts(tmp_path: Path, capsys, monkeypatch):
    rc_dir = cli_main(["rpp", "validate", str(tmp_path)])
    out_dir = json.loads(capsys.readouterr().out)
    rc_miss = cli_main(["rpp", "validate", str(tmp_path / "missing.rpp")])
    out_miss = json.loads(capsys.readouterr().out)
    _gate(
        "B069",
        rc_dir == 4 and out_dir["ok"] is False and rc_miss == 4 and out_miss["ok"] is False,
        f"rpp validate inconsistent on dir/missing: rc=({rc_dir},{rc_miss})",
        "Use _require_rpp_file() with expanduser() and explicit file/dir checks",
    )

    rpp = tmp_path / "proj.rpp"
    rpp.write_text('<REAPER_PROJECT 0.1 "7.77" 1\n  MARKER 1\n  <TRACK\n    NAME "T0"\n  >\n>\n', encoding="utf-8")
    rc_neg = cli_main(["rpp", "get", str(rpp), "track:-1:NAME"])
    out_neg = json.loads(capsys.readouterr().out)
    rc_mk = cli_main(["rpp", "get", str(rpp), "markers"])
    out_mk = json.loads(capsys.readouterr().out)
    rc_colon = cli_main(["rpp", "get", str(rpp), "track:0:CUSTOM:KEY"])
    out_colon = json.loads(capsys.readouterr().out)
    _gate(
        "B070",
        rc_neg == 2 and out_neg["ok"] is False and rc_mk == 0 and out_mk["ok"] is True and rc_colon == 0 and out_colon["ok"] is True,
        f"rpp get negative/colon/short-marker failed: neg={rc_neg}, mk={rc_mk}, colon={rc_colon}",
        "Reject negative track index, split(':', 2), and guard short MARKER lines",
    )

    wav = tmp_path / "tone.wav"
    _write_sine_wav(wav, sr=8000, duration_s=0.5, freq=440.0, amp=0.4)
    rc_flag = cli_main(["verify", "audio", str(wav), "--expect", "not_silent", "no_clipping"])
    capsys.readouterr()
    silent = tmp_path / "silent.wav"
    _write_sine_wav(silent, sr=8000, duration_s=0.5, freq=440.0, amp=0.0)
    rc_false = cli_main(["verify", "audio", str(silent), "--expect", "not_silent=false"])
    capsys.readouterr()
    bad_wav = tmp_path / "corrupt.wav"
    bad_wav.write_bytes(b"NOT_A_WAV_FILE")
    rc_bad = cli_main(["verify", "audio", str(bad_wav), "--expect", "not_silent"])
    out_bad = json.loads(capsys.readouterr().out)
    _gate(
        "B071",
        rc_flag == 0 and rc_false == 0 and rc_bad == 2 and out_bad["ok"] is False,
        f"verify audio flag/false/corrupt handling failed: ({rc_flag}, {rc_false}, {rc_bad})",
        "Support bare flags, boolean false, numeric floors, and catch wave.Error as exit 2 JSON",
    )

    jobs_file = tmp_path / "jobs.json"
    jobs_file.write_text(json.dumps([{"project": str(rpp), "script": str(tmp_path / "s.lua")}]), encoding="utf-8")
    fake_proof = Proof(
        status="error",
        reason_code="timeout",
        duration_ms=1000,
        log=[],
        state={},
        state_hash=None,
        result=None,
        save=None,
        error={"class": "timeout", "message": "timed out", "retriable": True},
        run_id="r_000001",
        run_dir=tmp_path / "runs/r_000001",
    )
    with patch("rac.runner.pool.Pool.__init__", return_value=None), patch("rac.runner.pool.Pool.map", return_value=[fake_proof]):
        rc_pool = cli_main(["pool", "exec", "--jobs", str(jobs_file), "--workers-root", str(tmp_path / "workers")])
    out_pool = json.loads(capsys.readouterr().out)
    _gate(
        "B072",
        rc_pool == 3 and out_pool["results"][0]["error"]["class"] == "timeout" and out_pool["results"][0]["run_dir"] is not None,
        f"pool exec dropped retriable code 3 or error/run_dir fields: rc={rc_pool} out={out_pool}",
        "Return exit code 3 when failed jobs are retriable and preserve error/save/run_dir",
    )


def test_b073_to_b077_media_contracts(tmp_path: Path, monkeypatch):
    wav = tmp_path / "src.wav"
    sf.write(wav, np.ones((16, 1), dtype="float32") * 0.25, 8000, subtype="FLOAT")
    for bad_map in [{"/": tmp_path}, {"": tmp_path}]:
        with pytest.raises(MediaError) as exc_info:
            _resolve("src.wav", project=tmp_path / "p.rpp", path_map=bad_map)
        _gate("B073", exc_info.value.code == "invalid_path_map", "Root/empty path_map prefix accepted", "Reject empty and '/' prefixes in _resolve")

    doc = parse(
        f'<REAPER_PROJECT 0.1 "7.77" 1\n  <TRACK\n    <ITEM\n      POSITION 0\n      LENGTH 0.002\n      <SOURCE WAVE\n        FILE "{wav}"\n      >\n    >\n  >\n>\n'
    )
    item_view = doc.project.tracks[0].items[0]
    item_audio = read_source(item_view)
    _gate("B074", item_audio.sample_rate == 8000 and len(item_audio.samples) == 16, "read_source rejected Item view", "Select active take when given an Item view")

    proj_file = tmp_path / "in.rpp"
    proj_file.write_text('<REAPER_PROJECT 0.1 "7.77" 1\n>\n', encoding="utf-8")
    for bad_kw in [{"sample_rate": True}, {"channels": False}, {"timeout": True}]:
        with pytest.raises(ValueError):
            render(proj_file, work_dir=tmp_path / "bad_render", **bad_kw)
    seed_res = tmp_path / "seed_res"
    (seed_res / "Effects").mkdir(parents=True)
    (seed_res / "Effects/custom.jsfx").write_text("desc:custom\n", encoding="utf-8")
    monkeypatch.setenv("RAC_REAPER_RESOURCE", str(seed_res))
    from rac.media import _prepare, _script

    prep_root, _, _ = _prepare(proj_file, tmp_path / "seeded_work", None)
    _gate(
        "B076",
        (prep_root / "resource/Effects/custom.jsfx").is_file(),
        "render/_prepare failed to seed Effects/ from RAC_REAPER_RESOURCE",
        "Copy Effects/ and plugin cache files in _seed_render_resource",
    )
    gen_lua = _script(tmp_path / "op.lua", "RUN.result = { ok = true }")
    _gate("B075", "--" not in gen_lua.read_text(encoding="utf-8"), "_script emitted comments or missed boundary", "Use BODY_PAT.subn and assert count == 1")

    with pytest.raises(ValueError):
        import_audio(proj_file, wav, work_dir=tmp_path / "bad_imp", position=True)
    with pytest.raises(MediaError) as imp_err:
        import_audio(proj_file, "C:/foreign/missing.wav", work_dir=tmp_path / "imp_map", path_map={"": tmp_path})
    _gate("B077", imp_err.value.code == "invalid_path_map", "import_audio ignored path_map in read_source", "Forward project and path_map to read_source() in import_audio()")


def test_b078_to_b084_verify_contracts(tmp_path: Path):
    corrupt = tmp_path / "bad.wav"
    corrupt.write_bytes(b"RIFF\x04\x00\x00\x00WAVE")
    with pytest.raises(AudioExpectError):
        expect_audio(corrupt)
    _gate("B078", True, "Corrupt WAV leaked wave.Error", "Catch wave.Error/EOFError in _read_mono")

    short_wav = tmp_path / "short_30ms.wav"
    _write_sine_wav(short_wav, sr=8000, duration_s=0.03, freq=440.0, amp=0.5)
    ae = expect_audio(short_wav)
    for fn in [
        lambda: ae.duration(float("nan")),
        lambda: ae.duration(0.03, tol=-0.1),
        lambda: ae.not_silent(float("nan")),
        lambda: ae.no_clipping(float("nan")),
        lambda: ae.lufs(float("nan")),
    ]:
        with pytest.raises(ValueError):
            fn()
    _gate("B079", True, "NaN or negative tolerance silently passed AudioExpect", "Validate finite numbers and nonnegative tolerances in AudioExpect")

    ae.dominant_freq(440.0, tol=25.0)
    _gate("B080", True, "dominant_freq failed on <50ms audio", "Clamp window length to min(n, ...)")

    coeffs_low_sr = _biquad_coeffs("shelf", 2000)
    short_lufs = measure_lufs(ae.pcm, ae.sr)
    _gate(
        "B081",
        coeffs_low_sr == (1.0, 0.0, 0.0, 0.0, 0.0) and short_lufs > -70.0,
        f"Low-SR biquad or <400ms LUFS failed: coeffs={coeffs_low_sr}, lufs={short_lufs}",
        "Bypass biquad stage above Nyquist and clamp LUFS block <= n",
    )

    doc = parse('<REAPER_PROJECT 0.1 "7.77" 1\n  <TRACK\n    NAME "01"\n    VOLPAN 1\n  >\n>\n')
    with pytest.raises(ExpectError):
        expect(doc).track(-1)
    with pytest.raises(ExpectError):
        expect(doc).line_value(doc.tracks()[0], "NAME", 0, "01")
    with pytest.raises(ExpectError):
        expect(doc).track(0).pan(0.0)
    with pytest.raises(ValueError):
        expect(doc).track(0).volume(float("nan"))
    _gate("B082", True, "Expect allowed negative indexing, raw IndexError, or NaN", "Validate non-bool nonnegative indices and finite targets in Expect")

    bad_proof = {
        "status": "ok",
        "reason_code": "completed",
        "duration_ms": 1,
        "log": ["not-a-dict"],
        "state": {},
        "state_hash": "12345678",
        "result": None,
        "save": None,
        "error": None,
    }
    with pytest.raises(ProofCheckError):
        proof_check(bad_proof)
    with pytest.raises(ValueError):
        is_noop_sequence([], window=0)
    _gate("B083", True, "proof_check leaked AttributeError or is_noop_sequence accepted window=0", "Validate log dict entries and window >= 1")

    doc_n1 = parse('<REAPER_PROJECT 0.1 "7.77" 1\n  <TRACK\n    NAME "01"\n  >\n>\n')
    doc_n2 = parse('<REAPER_PROJECT 0.1 "7.77" 1\n  <TRACK\n    NAME "1.0"\n  >\n>\n')
    diffs = semantic_diff(doc_n1, doc_n2)
    _gate("B084", any("NAME" in d for d in diffs), f"semantic_diff treated string NAME '01' == '1.0': {diffs}", "Do not float-coerce string-typed RPP fields in _line_eq")
    with pytest.raises(ValueError):
        semantic_diff(doc_n1, doc_n2, float_tol=float("nan"))
    with pytest.raises(ValueError):
        semantic_diff(doc_n1, doc_n2, float_tol=True)


def test_b085_to_b088_toolkit_install_and_shell_scripts(tmp_path: Path):
    tk_spec = importlib.util.spec_from_file_location(
        "toolkit_mod", ROOT / "integrations/agents/reaper-agent-cli/scripts/toolkit.py"
    )
    tk_mod = importlib.util.module_from_spec(tk_spec)
    tk_spec.loader.exec_module(tk_mod)
    body_f = tmp_path / "b.lua"
    body_f.write_text("local function body()\r\n  RUN.result = { ok = true }\r\nend\r\n", encoding="utf-8")
    out_f = tmp_path / "composed.lua"
    tk_mod.compose(body_f, out_f)
    _gate("B085", out_f.is_file(), "toolkit.compose failed on CRLF or comment-free entry.lua", "Use CRLF/comment-agnostic BODY_BOUNDARY regex")

    inst_spec = importlib.util.spec_from_file_location(
        "install_mod", ROOT / "integrations/agents/reaper-agent-cli/scripts/install.py"
    )
    inst_mod = importlib.util.module_from_spec(inst_spec)
    inst_spec.loader.exec_module(inst_mod)
    with pytest.raises(ValueError, match="bundle"):
        inst_mod.install(inst_mod.BUNDLE / "nested", ["qwen"], runtime_python=sys.executable)
    rep = inst_mod.install(tmp_path / "dedup_proj", ["qwen", "qwen"], runtime_python=sys.executable)
    _gate("B086", list(rep["skills"].keys()) == ["qwen"], "install() failed on duplicate harnesses or allowed nested bundle target", "Deduplicate harnesses and forbid project inside BUNDLE")

    bs_txt = (ROOT / "scripts/bootstrap-reaper.sh").read_text(encoding="utf-8")
    xv_txt = (ROOT / "scripts/xvfb-run").read_text(encoding="utf-8")
    _gate(
        "B087",
        "ensure_luac_link" in bs_txt and "abspath_of" in bs_txt,
        "bootstrap-reaper.sh missing luac5.4 symlink or relative REACLI_PREFIX normalization",
        "Normalize paths via abspath_of and symlink luac5.4 -> luac in deps()",
    )
    xv_help = subprocess.run(["bash", str(ROOT / "scripts/xvfb-run")], capture_output=True, text=True)
    xv_bad_s = subprocess.run(["bash", str(ROOT / "scripts/xvfb-run"), "-s"], capture_output=True, text=True)
    _gate(
        "B088",
        xv_help.returncode == 2 and xv_bad_s.returncode == 2 and "--server-args" in xv_txt and "terminate_tree" in xv_txt,
        "scripts/xvfb-run missing -s option parsing, display newline guard, or child tree cleanup",
        "Support -a/-s/-n/-e/-- loop, wait for newline on displayfd, and terminate child tree on exit",
    )
