from __future__ import annotations
import configparser, ctypes.util, importlib.resources, json, math, os, re, shutil, signal, subprocess, sys
from dataclasses import asdict, dataclass
from pathlib import Path

class EnvironmentError(RuntimeError): pass
@dataclass
class Check: name: str; status: str; detail: str; hint: str = ""

def resolve_executable(value: str) -> str:
    if isinstance(value, str) and value.strip() and (found := shutil.which(os.path.expanduser(value))): return os.path.abspath(found)
    raise EnvironmentError(f"Executable not found or not executable: {value if isinstance(value, str) and value.strip() else repr(value)}")

def find_luac(explicit: str | None = None) -> str:
    override = explicit or os.environ.get("RAC_LUAC_BIN")
    cands = [override] if override else ["luac5.4", "luac54", "luac5.3", "luac53", "luac"] + (["/opt/homebrew/opt/lua@5.4/bin/luac", "/usr/local/opt/lua@5.4/bin/luac"] if sys.platform == "darwin" else [])
    failures = []
    for c in cands:
        try:
            b = resolve_executable(c); p = subprocess.run([b, "-v"], stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=5); ver = p.stdout + p.stderr
            if p.returncode == 0 and re.search(r"Lua 5\.[34](?:\D|$)", ver): return b
            failures.append(f"{c}: requires Lua 5.3 or 5.4, got {ver.strip()}")
        except (EnvironmentError, OSError, subprocess.TimeoutExpired) as exc: failures.append(str(exc))
    raise EnvironmentError("Install Lua 5.4 (macOS: brew install lua@5.4), or set RAC_LUAC_BIN. " + "; ".join(failures))

def run_bounded(command: list[str], *, timeout: float = 15, env=None):
    if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or not math.isfinite(float(timeout)) or timeout <= 0: raise ValueError("timeout must be positive and finite")
    with subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env, start_new_session=(os.name == "posix")) as proc:
        try: out, err = proc.communicate(timeout=float(timeout)); return subprocess.CompletedProcess(command, proc.returncode, out, err)
        except BaseException:
            if os.name == "posix":
                try: os.killpg(proc.pid, signal.SIGKILL)
                except ProcessLookupError: pass
            else: proc.kill()
            try: proc.wait(timeout=2)
            except subprocess.TimeoutExpired: pass
            for s in (proc.stdout, proc.stderr):
                if s: s.close()
            raise

def doctor(*, profile: str = "full", reaper_bin: str | None = None, resource: str | Path | None = None) -> dict:
    from rac import __version__; from rac.resources import asset; from rac.rpp import parse; from rac.runner import platform; from rac.verify.audio import _pcm_rms
    if profile not in {"offline", "lua", "runner", "full"}: raise ValueError(f"unknown profile: {profile}")
    checks: list[Check] = []; add = lambda n, s, d, h="": checks.append(Check(n, s, str(d), h))
    add("python", "ok", sys.version.split()[0])
    try:
        for k in ("knowledge/rpp_schema.json", "knowledge/api_index.json"): json.loads(asset(k).read_text(encoding="utf-8"))
        parse(asset("defaults/minimal_after_reaper_save.rpp").read_text(encoding="utf-8")); assert asset("lua/entry.lua").is_file()
        assert all(asset(f"lua/stdlib/{n}.lua").is_file() for n in {"env", "fx", "item", "marker", "midi", "project", "render", "routing", "snapshot", "take", "track"})
        for ini in ("reaper_headless.ini", "reaper_macos.ini"): assert importlib.resources.files("rac.runner").joinpath(f"assets/{ini}").is_file(), ini
        add("package_data", "ok", "Lua templates, schema, API index, defaults and platform INIs present")
    except (OSError, ValueError, AssertionError) as exc: add("package_data", "error", f"Missing or invalid packaged assets: {exc}", "Reinstall reacli")
    try: _pcm_rms(b"\x00\x00"); add("audio", "ok", "PCM checks available")
    except Exception as exc: add("audio", "error", exc, "Reinstall reacli")
    if profile in {"lua", "full"}:
        try: add("luac", "ok", find_luac())
        except EnvironmentError as exc: add("luac", "error", exc, "Debian/Ubuntu: apt-get install lua5.4; macOS: brew install lua@5.4")
    if profile in {"runner", "full"}:
        add("platform", "ok" if (platform.IS_LINUX or platform.IS_MAC) else "error", sys.platform, "" if (platform.IS_LINUX or platform.IS_MAC) else "REAPER execution supports Linux and macOS; offline tools work on Windows")
        binary = None
        try:
            binary = resolve_executable(platform.find_reaper(reaper_bin)); add("reaper", "ok", binary)
            try:
                hr = run_bounded([binary, "-help"], timeout=10); usage = hr.stdout + hr.stderr; absent = [f for f in ("-cfgfile", "-renderproject", "scriptfile.lua") if f not in usage]
                mac_h = platform.IS_MAC and hr.returncode == 1 and not absent and bool(re.search(r"^\s*Usage:\s*reaper\s+\[options\]", usage, re.I | re.M)); ok = not absent and (hr.returncode == 0 or mac_h)
                add("reaper_cli", "ok" if ok else "error", "Missing CLI capabilities: " + ", ".join(absent) if absent else ("Official positional Lua, -cfgfile and -renderproject supported" + (" (macOS help exits 1)" if mac_h else "") if ok else f"Help exited {hr.returncode}"), "Use a current official REAPER 7.x executable; run doctor --smoke")
            except (OSError, subprocess.TimeoutExpired) as exc: add("reaper_cli", "error", exc, "Check shared libraries and use the real REAPER executable")
        except (EnvironmentError, FileNotFoundError) as exc: add("reaper", "error", exc, "Install REAPER from https://www.reaper.fm/download.php; set RAC_REAPER_BIN to the real executable")
        if platform.IS_LINUX:
            for lib in ("gtk-3", "asound"): loc = ctypes.util.find_library(lib); add(lib, "ok" if loc else "error", loc or "shared library missing", "Install GTK3 and ALSA; see docs/environment.md")
            lame = ctypes.util.find_library("mp3lame"); add("mp3", "ok" if lame else "warning", lame or "MP3 encoder missing (WAV works without it)")
            if os.environ.get("DISPLAY"):
                if shutil.which("xdpyinfo"):
                    try: d = run_bounded(["xdpyinfo"], timeout=5); add("display", "ok" if d.returncode == 0 else "error", os.environ["DISPLAY"], "DISPLAY must point to a reachable X server")
                    except (OSError, subprocess.TimeoutExpired) as exc: add("display", "error", exc)
                else: add("display", "warning", "DISPLAY set, connectivity unverified; run doctor --smoke")
            elif os.environ.get("RAC_NO_XVFB") == "1": add("display", "warning", "RAC_NO_XVFB=1 with no DISPLAY; run doctor --smoke to verify your backend")
            else:
                for n in ("xvfb-run", "Xvfb", "xauth"): loc = shutil.which(n); add(n, "ok" if loc else "error", loc or "missing", "Install xvfb + xauth. RPM distributions may also need an xvfb-run wrapper; see docs/environment.md")
            if binary:
                rb = Path(binary).resolve()
                for p in (rb, rb.with_name("libSwell.so")):
                    if not p.is_file(): add(p.name + "_linkage", "error", f"Missing {p}", "Point RAC_REAPER_BIN at the actual REAPER binary, not a shell wrapper")
                    elif shutil.which("ldd"):
                        try: rl = run_bounded(["ldd", str(p)], timeout=10); out = rl.stdout + rl.stderr; miss = [ln.strip() for ln in out.splitlines() if "not found" in ln]; add(p.name + "_linkage", "error" if miss or rl.returncode else "ok", "\n".join(miss) or (out.strip() if rl.returncode else "All linked libraries resolved"))
                        except (OSError, subprocess.TimeoutExpired) as exc: add(p.name + "_linkage", "error", exc)
                    else: add("ldd", "warning", "ldd unavailable; use doctor --smoke")
        env_res = os.environ.get("RAC_REAPER_RESOURCE") or os.environ.get("RAC_RESOURCE_DIR")
        raw_res = Path(resource).expanduser() if resource else (Path(env_res).expanduser() if env_res else None)
        if (res := platform.resource_dir(resource)) is not None:
            sym = (raw_res is not None and raw_res.is_symlink()) or (res / "reaper.ini").is_symlink(); res = res.expanduser().resolve(); parent = res
            while not parent.exists() and parent != parent.parent: parent = parent.parent
            ini = res / "reaper.ini"; writable = (not sym) and parent.is_dir() and os.access(parent, os.W_OK | os.X_OK) and (not ini.exists() or os.access(ini, os.W_OK))
            add("resource_writable", "ok" if writable else "error", f"Symlink resource rejected: {raw_res or ini}" if sym else res, "Choose a real directory and non-symlink reaper.ini" if sym else "")
            pname = "macOS" if platform.IS_MAC else "Linux" if platform.IS_LINUX else "REAPER"
            if platform.IS_MAC and not platform.IS_LINUX:
                try:
                    cfg, _ = platform._parse_ini_casefold(ini.read_text(encoding="utf-8") if ini.is_file() else ""); seed, ready = platform._mac_audio_seed(cfg), platform.resource_ready(res)
                    add("resource_config", "ok" if ready else "warning", ini if ready else f"macOS resource needs initialization: {ini}", "" if ready else "Run reacli init --resource PATH to " + ("copy missing CoreAudio options from the initialized local REAPER INI" if seed else "repair startup settings while preserving the selected CoreAudio output"))
                except (configparser.Error, OSError, UnicodeError, EnvironmentError) as exc: add("resource_config", "error", exc, "Initialize an output in REAPER Preferences > Audio > Device, then run reacli init; or pass --resource PATH with an initialized reaper.ini. Repair invalid INI files first")
            elif not ini.exists(): add("resource_config", "warning", f"reaper.ini will be initialized on first {pname} run", "Run reacli init --resource PATH to initialize it now")
            else: ready = platform.resource_ready(res); add("resource_config", "ok" if ready else "warning", ini, "" if ready else f"{pname} runner repairs required dummy-audio settings before execution")
        else: add("resource_config", "warning", "No isolated REAPER resource directory selected", "Pass --resource PATH or set RAC_REAPER_RESOURCE")
    return {"ok": all(c.status != "error" for c in checks), "version": __version__, "profile": profile, "checks": [asdict(c) for c in checks]}
