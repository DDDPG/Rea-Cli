from __future__ import annotations
import math, shutil, struct, tempfile, time, wave
from pathlib import Path

def smoke_check(*, reaper_bin=None, seed_resource=None, render=False, timeout=60, work_dir=None) -> dict:
    from rac.environment import resolve_executable, run_bounded
    from rac.luagen import generate
    from rac.resources import read_text
    from rac.rpp import parse
    from rac.rpp.parser import quote_value
    from rac.runner import platform, run
    from rac.runner.pool import _reject_tree_symlinks
    from rac.verify import expect, expect_audio
    temporary = retained = None
    try:
        if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or not math.isfinite(float(timeout)) or timeout <= 0:
            raise ValueError("timeout must be positive and finite")
        deadline = time.monotonic() + float(timeout)
        if work_dir:
            exp = Path(work_dir).expanduser(); exp.mkdir(parents=True, exist_ok=True)
            root = Path(tempfile.mkdtemp(prefix="reacli_smoke_", dir=exp)).resolve(); retained = str(root)
        else:
            temporary = tempfile.TemporaryDirectory(prefix="reacli_smoke_"); root = Path(temporary.name)
        res = root / "resource"
        if seed_resource is not None:
            sp = Path(seed_resource).expanduser()
            if sp.is_symlink(): raise ValueError(f"seed_resource must not be a symlink: {sp}")
            if sp.exists():
                if not sp.is_dir(): raise NotADirectoryError(f"seed_resource is not a directory: {sp}")
                _reject_tree_symlinks(sp, "seed_resource"); shutil.copytree(sp, res)
        platform.ensure_resource(res)
        project, saved = root / "input.rpp", root / "saved.rpp"
        project.write_text(read_text("examples/minimal.rpp"), encoding="utf-8")
        proof = run(project, generate({"ops": [{"op": "track.create", "args": [0, "reacli smoke"]}]}, root / "smoke.lua"), save_as=saved, reaper_bin=reaper_bin, resource=res, run_root=root / "runs", timeout=max(0.5, deadline - time.monotonic()))
        if not proof.ok: raise RuntimeError(f"{proof.reason_code}: {proof.error}; artifacts: {proof.run_dir if retained else 'use --work-dir to retain logs'}")
        expect(parse(saved)).track_count(1).track(0).name("reacli smoke")
        detail = "Generated Lua executed; valid proof and saved project verified"
        if render:
            if (rem := deadline - time.monotonic()) <= 0: raise TimeoutError("Smoke test budget exhausted before render stage")
            source, output, sr = root / "source.wav", root / "rendered.wav", 8000
            with wave.open(str(source), "wb") as wav:
                wav.setnchannels(1); wav.setsampwidth(2); wav.setframerate(sr)
                wav.writeframes(b"".join(struct.pack("<h", round(0.25 * 32767 * math.sin(2 * math.pi * 440 * i / sr))) for i in range(sr)))
            rp = root / "render.rpp"
            rp.write_text(f'<REAPER_PROJECT 0.1 "7.0" 1\n  SAMPLERATE 8000 1 0\n  RENDER_FILE {quote_value(str(output))}\n  RENDER_PATTERN ""\n  RENDER_FMT 0 2 8000\n  RENDER_RANGE 1 0 0 0 0\n  <TRACK\n    NAME "sine"\n    VOLPAN 1 0 1 -1\n    <ITEM\n      POSITION 0\n      LENGTH 1\n      VOLPAN 1 0 1 -1\n      <SOURCE WAVE\n        FILE {quote_value(str(source))}\n      >\n    >\n  >\n>\n', encoding="utf-8")
            proc = run_bounded(platform.build_command(resolve_executable(platform.find_reaper(reaper_bin)), "-renderproject", str(rp), "-nosplash", "-ignoreerrors", resource=res), timeout=rem)
            (root / "render.log").write_text(proc.stdout + proc.stderr, encoding="utf-8")
            if proc.returncode: raise RuntimeError(f"Render exited {proc.returncode}: {proc.stderr[-1000:]}")
            expect_audio(output).duration(1, tol=0.1).not_silent().no_clipping().dominant_freq(440, tol=5)
            detail += "; WAV render passed duration, non-silence, clipping and 440 Hz checks"
        return {"name": "smoke", "status": "ok", "detail": detail, "hint": "", "artifacts": retained}
    except Exception as exc:
        return {"name": "smoke", "status": "error", "detail": f"{type(exc).__name__}: {exc}", "hint": "Run with --work-dir to retain logs. Check REAPER first-launch dialogs and external dependencies.", "artifacts": retained}
    finally:
        if temporary: temporary.cleanup()
