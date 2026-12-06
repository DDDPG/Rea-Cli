from pathlib import Path
from types import SimpleNamespace
import subprocess
import sys
import pytest

from rac import environment as E
from rac.resources import export_resources
from rac.runner import platform as P
from rac.runner import pool as pool_mod
from rac.runner.runner import _validate_proof, run
from rac.smoke import smoke_check


def test_b021_linux_ensure_resource_seeds_vst_and_jsfx_caches(tmp_path, monkeypatch):
    monkeypatch.setattr(P, "IS_LINUX", True)
    monkeypatch.setattr(P, "IS_MAC", False)
    home = tmp_path / "home"
    native = home / ".config/REAPER"
    native.mkdir(parents=True)
    (native / "reaper-vstplugins64.ini").write_text("[vstcache]\nreasynth.vst.so=1\n", encoding="utf-8")
    (native / "reaper-jsfx.ini").write_text("REV 1\n", encoding="utf-8")
    (native / "reaper.ini").write_text("[reaper]\nprivate_pref=secret\n", encoding="utf-8")
    monkeypatch.setattr(Path, "home", lambda: home)
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "xdg"))
    monkeypatch.delenv("RAC_REAPER_RESOURCE", raising=False)
    monkeypatch.delenv("RAC_RESOURCE_DIR", raising=False)
    target = tmp_path / "worker"
    P.ensure_resource(target)
    assert (target / "reaper-vstplugins64.ini").is_file() and (target / "reaper-jsfx.ini").is_file(), (
        "[B021] Linux ensure_resource failed to seed VST/JSFX indexes with vst_scan=2 | Hint: copy reaper-vstplugins64.ini/reaper-jsfx.ini in _seed_plugin_indexes()"
    )
    assert "private_pref" not in (target / "reaper.ini").read_text(encoding="utf-8")


def test_b022_b023_duplicate_and_uppercase_ini_sections(tmp_path, monkeypatch):
    monkeypatch.setattr(P, "IS_LINUX", True)
    monkeypatch.setattr(P, "IS_MAC", False)
    ini = tmp_path / "reaper.ini"
    ini.write_text("[audioconfig]\naudiodev=ALSA\nmode=1\n[audioconfig]\naudiodev=dummy\nmode=0\n[reaper]\naudiocfgopen=0\n", encoding="utf-8")
    assert not P.resource_ready(tmp_path), "[B022] Duplicate [audioconfig] section passed resource_ready | Hint: detect duplicate sections in _parse_ini_casefold()"
    ini.write_text("[AUDIOCONFIG]\naudiodev=dummy\nmode=0\n[REAPER]\naudiocfgopen=0\n", encoding="utf-8")
    assert P.resource_ready(tmp_path), "[B023] Uppercase [REAPER]/[AUDIOCONFIG] failed resource_ready | Hint: casefold section headers in _parse_ini_casefold()"


def test_b024_empty_ini_template_places_vst_scan_under_reaper_section(tmp_path, monkeypatch):
    monkeypatch.setattr(P, "IS_LINUX", True)
    monkeypatch.setattr(P, "IS_MAC", False)
    bad_tpl = tmp_path / "headless.ini"
    bad_tpl.write_text("[reaper]\naudiocfgopen=0\n[audioconfig]\naudiodev=dummy\nmode=0\n", encoding="utf-8")
    monkeypatch.setattr(P, "_HEADLESS_INI", bad_tpl)
    res = tmp_path / "res"
    P.ensure_resource(res)
    cfg, _ = P._parse_ini_casefold((res / "reaper.ini").read_text(encoding="utf-8"))
    assert cfg.get("reaper", "vst_scan") == "2" and not cfg.has_option("audioconfig", "vst_scan"), (
        "[B024] vst_scan=2 appended to wrong INI section | Hint: use section-aware _rewrite_ini() for template seeding"
    )


def test_b025_linux_build_command_expands_and_resolves_resource(tmp_path, monkeypatch):
    monkeypatch.setattr(P, "IS_LINUX", True)
    monkeypatch.setattr(P, "IS_MAC", False)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("RAC_NO_XVFB", "1")
    cmd = P.build_command("/opt/REAPER/reaper", "-nosplash", resource="~/myres")
    assert cmd[2] == str((tmp_path / "myres" / "reaper.ini").resolve()), (
        f"[B025] Linux build_command left ~ unexpanded: {cmd} | Hint: call Path(resource).expanduser().resolve() on Linux"
    )


def test_b026_validate_proof_checks_duration_and_save_contract():
    base = {
        "status": "ok",
        "reason_code": "completed",
        "duration_ms": 5,
        "log": [],
        "state": {},
        "state_hash": "1234abcd",
        "result": {},
        "error": None,
        "save": None,
    }
    assert _validate_proof({**base, "duration_ms": True}) is not None
    assert _validate_proof({**base, "duration_ms": -1}) is not None
    assert _validate_proof({**base, "save": {"saved": False}}) is not None
    assert _validate_proof(base, require_save=True) is not None


def test_b027_b028_run_rejects_bool_or_str_timeout_and_no_orphan_rundir(tmp_path):
    for bad in (True, False, "60"):
        p = run(tmp_path / "missing.rpp", tmp_path / "missing.lua", timeout=bad, run_root=tmp_path / "runs")
        assert p.reason_code == "fatal", f"[B027] run() accepted invalid timeout={bad!r} | Hint: reject bool and non-numeric timeout"
    p2 = run(tmp_path / "missing.rpp", tmp_path / "missing.lua", timeout=5, run_root=tmp_path / "runs")
    assert p2.reason_code == "fatal" and not (tmp_path / "runs" / "r_000001").exists(), (
        "[B028] Missing input files still allocated orphan run_dir r_000001 | Hint: verify project.is_file() and script.is_file() before _alloc_run_id()"
    )


def test_b029_stale_save_as_fails_proof_instead_of_returning_ok(tmp_path, monkeypatch):
    import json
    import rac.runner.runner as R

    proj = tmp_path / "in.rpp"
    scr = tmp_path / "s.lua"
    out = tmp_path / "out.rpp"
    proj.write_text("<REAPER_PROJECT 0.1 7.0 1\n>\n", encoding="utf-8")
    scr.write_text("", encoding="utf-8")
    out.write_text("stale content\n", encoding="utf-8")
    monkeypatch.setattr(R.platform, "resource_dir", lambda _: None)
    helper = tmp_path / "fake_reaper.py"
    helper.write_text(
        "import json, os, pathlib\n"
        "p = pathlib.Path(os.environ['RAC_RUN_DIR']) / 'proof.json'\n"
        "p.write_text(json.dumps({'status':'ok','reason_code':'completed','duration_ms':1,'log':[],'state':{},'state_hash':'deadbeef','result':{'ok':True},'error':None,'save':{'saved':True,'path':os.environ['RAC_SAVE_AS']}}))\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(R.platform, "build_command", lambda *a, **k: [sys.executable, str(helper)])
    proof = run(proj, scr, save_as=out, reaper_bin=sys.executable, run_root=tmp_path / "runs")
    assert not proof.ok and proof.reason_code == "save_failed", (
        f"[B029] Stale untouched save_as returned ok={proof.ok} ({proof.reason_code}) | Hint: fail with save_failed when stale_save is detected"
    )


def test_b030_b031_pool_cache_files_and_mac_force_rebuild(tmp_path, monkeypatch):
    assert "reaper-vstplugins64.ini" in pool_mod.PLUGIN_CACHE_FILES, (
        "[B030] PLUGIN_CACHE_FILES missing reaper-vstplugins64.ini | Hint: include x86_64 VST cache file"
    )
    monkeypatch.setattr(pool_mod.platform, "IS_MAC", True)
    monkeypatch.setattr(pool_mod.platform, "IS_LINUX", False)
    home = tmp_path / "home"
    native = home / "Library/Application Support/REAPER/reaper.ini"
    native.parent.mkdir(parents=True)
    native.write_text("[reaper]\ncoreaudiooutdevnew=Test Output\n", encoding="utf-8")
    monkeypatch.setattr(Path, "home", lambda: home)
    app = tmp_path / "REAPER.app"
    (app / "Contents/MacOS").mkdir(parents=True)
    (app / "Contents/MacOS/REAPER").write_text("bin", encoding="utf-8")
    worker = tmp_path / "w0"
    pool_mod.make_worker(worker, source_app=str(app), copy_app=False)
    (worker / "corrupt.lock").write_text("stale", encoding="utf-8")
    pool_mod.make_worker(worker, source_app=str(app), copy_app=False, force_rebuild=True)
    assert not (worker / "corrupt.lock").exists(), (
        "[B031] macOS make_worker(copy_app=False, force_rebuild=True) left stale worker files intact | Hint: clean worker_dir contents when force_rebuild=True"
    )


def test_b032_b033_pool_input_output_conflict_and_broken_worker_recovery(tmp_path, monkeypatch):
    monkeypatch.setattr(pool_mod.platform, "IS_LINUX", True)
    monkeypatch.setattr(pool_mod.platform, "IS_MAC", False)
    monkeypatch.setattr(pool_mod.platform, "find_reaper", lambda *a: sys.executable)
    p = pool_mod.Pool(tmp_path / "workers", 1)
    shared = tmp_path / "shared.rpp"
    scr = tmp_path / "s.lua"
    shared.write_text("<REAPER_PROJECT 0.1 7.0 1\n>\n", encoding="utf-8")
    scr.write_text("", encoding="utf-8")
    with pytest.raises(pool_mod.PoolBlocked, match="output_conflict"):
        p.map([{"project": str(shared), "script": str(scr), "save_as": str(shared)}])

    calls = {"rebuild": 0}
    orig_rebuild = p._rebuild

    def flaky_rebuild(idx):
        calls["rebuild"] += 1
        if calls["rebuild"] == 1:
            raise RuntimeError("transient rebuild failure")
        return orig_rebuild(idx)

    monkeypatch.setattr(p, "_rebuild", flaky_rebuild)
    monkeypatch.setattr(
        pool_mod,
        "run",
        lambda *a, **kw: SimpleNamespace(ok=False, status="error", reason_code="reaper_crash")
        if calls["rebuild"] == 0
        else SimpleNamespace(ok=True, status="ok", reason_code="completed"),
    )
    first = p.map([{"project": str(shared), "script": str(scr)}])[0]
    assert first.reason_code == "fatal"
    second = p.map([{"project": str(shared), "script": str(scr)}])[0]
    assert second.ok and calls["rebuild"] == 2, (
        "[B033] Failed worker rebuild poisoned subsequent Pool.map() jobs | Hint: track _broken workers and rebuild on next _checkout()"
    )


def test_b034_b035_b036_environment_executable_symlink_and_doctor(tmp_path, monkeypatch):
    with pytest.raises(E.EnvironmentError):
        E.resolve_executable("")
    real_exe = tmp_path / "real_tool"
    real_exe.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    real_exe.chmod(0o755)
    sym_exe = tmp_path / "venv_python_alias"
    sym_exe.symlink_to(real_exe)
    assert Path(E.resolve_executable(str(sym_exe))).name == "venv_python_alias", (
        "[B034] resolve_executable dereferenced symlink name | Hint: use os.path.abspath(found) instead of Path(found).resolve()"
    )
    with pytest.raises(ValueError):
        E.run_bounded([sys.executable, "-c", "pass"], timeout=True)
    with pytest.raises(subprocess.TimeoutExpired):
        E.run_bounded(
            [sys.executable, "-c", "import os, subprocess, time; subprocess.Popen([os.sys.executable, '-c', 'import time; time.sleep(10)'], start_new_session=True); time.sleep(10)"],
            timeout=0.2,
        )
    monkeypatch.setattr(P, "IS_LINUX", True)
    monkeypatch.setattr(P, "IS_MAC", False)
    real_res = tmp_path / "real_res"
    real_res.mkdir()
    sym_res = tmp_path / "sym_res"
    sym_res.symlink_to(real_res, target_is_directory=True)
    report = E.doctor(profile="runner", reaper_bin=str(real_exe), resource=sym_res)
    checks = {c["name"]: c for c in report["checks"]}
    assert checks["resource_writable"]["status"] == "error", (
        "[B036] doctor() accepted symlink resource directory that ensure_resource rejects | Hint: check raw_res.is_symlink() in doctor()"
    )


def test_b037_b038_smoke_missing_seed_and_export_dangling_symlink(tmp_path):
    not_dir = tmp_path / "seed_is_file.txt"
    not_dir.write_text("bad", encoding="utf-8")
    res = smoke_check(seed_resource=not_dir, timeout=5)
    assert res["status"] == "error" and "NotADirectoryError" in res["detail"], (
        f"[B037] smoke_check accepted file as seed_resource: {res} | Hint: raise NotADirectoryError when seed_resource exists and is not a directory"
    )
    sym_seed = tmp_path / "sym_seed"
    sym_seed.mkdir()
    (sym_seed / "bad.ini").symlink_to(not_dir)
    res_sym = smoke_check(seed_resource=sym_seed, timeout=5)
    assert res_sym["status"] == "error", (
        f"[B037] smoke_check accepted symlink inside seed_resource: {res_sym} | Hint: call _reject_tree_symlinks(seed_path) before copytree"
    )
    dest = tmp_path / "export_target"
    dest.mkdir()
    (dest / "minimal.rpp").symlink_to(tmp_path / "dangling_target")
    with pytest.raises(FileExistsError):
        export_resources(dest)
    assert not (dest / "entry.lua").exists(), (
        "[B038] export_resources wrote partial files before hitting dangling symlink | Hint: check candidate.exists() or candidate.is_symlink() during preflight"
    )
