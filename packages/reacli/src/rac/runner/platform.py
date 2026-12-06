from __future__ import annotations
import configparser, os, shutil, sys
from pathlib import Path
from rac.environment import EnvironmentError

IS_MAC, IS_LINUX = sys.platform == "darwin", sys.platform.startswith("linux")
_MAC_CANDIDATES = ["/Applications/REAPER.app/Contents/MacOS/REAPER", str(Path.home() / "Applications/REAPER.app/Contents/MacOS/REAPER")]
_LINUX_CANDIDATES = ["reaper", "/opt/REAPER/reaper", "/usr/local/bin/reaper", str(Path.home() / "opt/REAPER/reaper")]
_HEADLESS_INI = Path(__file__).resolve().parent / "assets" / "reaper_headless.ini"
_HEADLESS_FALLBACK, _MAC_FALLBACK = "[audioconfig]\naudiodev=dummy\nmode=0\n\n[reaper]\naudiocfgopen=0\n", "[reaper]\naudiocfgopen=0\n"
_MAC_INI = _HEADLESS_INI.with_name("reaper_macos.ini")
_MAC_AUDIO_KEYS = ("coreaudioindevnew", "coreaudiooutdevnew", "coreaudiosrate", "coreaudiosrateuse", "coreaudiobs", "coreaudiobsuse", "coreaudioignorereset", "coreaudioignprojsr")
_LINUX_CACHE_NAMES = ("reaper-vstplugins64.ini", "reaper-vstplugins_arm64.ini", "reaper-jsfx.ini")

def _parse_ini_casefold(text: str) -> tuple[configparser.ConfigParser, dict[str, list[dict[str, str]]]]:
    norm, blocks, cur = [], {}, None
    for line in text.splitlines():
        if (s := line.strip()).startswith("[") and s.endswith("]"): sec = s[1:-1].strip().lower(); cur = {}; blocks.setdefault(sec, []).append(cur); norm.append(f"[{sec}]")
        else:
            if cur is not None and "=" in s and not s.startswith((";", "#")): k, v = s.split("=", 1); cur[k.strip().lower()] = v.strip()
            norm.append(line)
    cfg = configparser.ConfigParser(interpolation=None, strict=False)
    if text.strip(): cfg.read_string("\n".join(norm))
    return cfg, blocks

_mac_audio_configured = lambda cfg: bool(cfg.get("reaper", "coreaudiooutdevnew", fallback="").strip())

def _mac_audio_seed(config: configparser.ConfigParser) -> dict[str, str]:
    if _mac_audio_configured(config): return {}
    source = Path.home() / "Library/Application Support/REAPER/reaper.ini"
    try: native, _ = _parse_ini_casefold(source.read_text(encoding="utf-8") if source.exists() else "")
    except (configparser.Error, OSError, UnicodeError) as exc: raise EnvironmentError(f"Cannot read CoreAudio configuration from {source}: {exc}") from exc
    if not _mac_audio_configured(native): raise EnvironmentError("macOS REAPER needs an initialized CoreAudio output selection. Launch REAPER once, choose an output in Preferences > Audio > Device, then run reacli init again; or supply --resource with an initialized reaper.ini. Only CoreAudio options are copied into the dedicated automation resource.")
    return {k: native.get("reaper", k) for k in _MAC_AUDIO_KEYS if native.has_option("reaper", k) and not config.get("reaper", k, fallback="").strip()}

def _resource_settings() -> dict[str, dict[str, str]]:
    if IS_LINUX: return {"audioconfig": {"audiodev": "dummy", "mode": "0"}, "reaper": {"audiocfgopen": "0"}}
    if IS_MAC: return {"reaper": {"audiocfgopen": "0"}}
    raise EnvironmentError("REAPER execution currently supports Linux and macOS")

def find_reaper(reaper_bin: str | None = None) -> str:
    if chosen := (reaper_bin or os.environ.get("RAC_REAPER_BIN")): return chosen
    if found := next((c for c in (_MAC_CANDIDATES if IS_MAC else _LINUX_CANDIDATES) if Path(c).exists() or shutil.which(c)), None): return found
    raise FileNotFoundError("REAPER binary not found; set RAC_REAPER_BIN")

def resource_dir(explicit: str | os.PathLike | None = None) -> Path | None:
    if chosen := (explicit or os.environ.get("RAC_REAPER_RESOURCE") or os.environ.get("RAC_RESOURCE_DIR")): return Path(chosen).expanduser().resolve()
    return Path(os.environ.get("XDG_CACHE_HOME", str(Path.home() / ".cache"))).expanduser().resolve() / "reacli/reaper" if IS_LINUX else (Path.home() / "Library/Caches/reacli/reaper" if IS_MAC else None)

def resource_ready(resource: str | os.PathLike) -> bool:
    req, ini = Path(resource).expanduser(), Path(resource) / "reaper.ini"
    if req.is_symlink() or (req / "reaper.ini").is_symlink() or not ini.is_file(): return False
    try:
        cfg, blocks = _parse_ini_casefold(ini.read_text(encoding="utf-8"))
        return not any(not (sb := blocks.get(sec, [])) or any(b.get(k) != v for b in sb for k, v in vals.items()) for sec, vals in _resource_settings().items()) and (not IS_MAC or IS_LINUX or _mac_audio_configured(cfg))
    except (configparser.Error, OSError, UnicodeError): return False

def _seed_plugin_indexes(resource: Path) -> None:
    if IS_MAC and not IS_LINUX:
        for name in ("reaper-vstplugins_arm64.ini", "reaper-vstplugins64.ini"):
            if (src := Path.home() / "Library/Application Support/REAPER" / name).is_file() and not src.is_symlink() and not (resource / name).exists(): shutil.copyfile(src, resource / name)
    elif IS_LINUX:
        cands = [Path(v).expanduser() for k in ("RAC_REAPER_RESOURCE", "RAC_RESOURCE_DIR") if (v := os.environ.get(k))] + [Path(os.environ.get("XDG_CACHE_HOME", str(Path.home() / ".cache"))).expanduser() / "reacli/reaper", Path.home() / ".config/REAPER", Path("/opt/reaper_env/resource")]
        for base in cands:
            try:
                if not base.is_dir() or base.is_symlink() or base.resolve() == resource.resolve(): continue
            except OSError: continue
            for name in _LINUX_CACHE_NAMES:
                if (src := base / name).is_file() and not src.is_symlink() and not (resource / name).exists(): shutil.copyfile(src, resource / name)

def _rewrite_ini(text: str, wanted: dict[str, dict[str, str]]) -> str:
    out, seen_sec, sec, seen_k = [], set(), "", set()
    flush = lambda: out.extend(f"{k}={v}" for k, v in wanted.get(sec, {}).items() if k not in seen_k)
    for line in text.splitlines():
        if (s := line.strip()).startswith("[") and s.endswith("]"): flush(); sec, seen_k = s[1:-1].strip().lower(), set(); seen_sec.add(sec)
        elif "=" in s and not s.startswith((";", "#")) and (k := s.split("=", 1)[0].strip().lower()) in wanted.get(sec, {}): line = f"{k}={wanted[sec][k]}"; seen_k.add(k)
        out.append(line)
    flush()
    for s_name, vals in wanted.items():
        if s_name not in seen_sec: out.append(f"[{s_name}]"); out.extend(f"{k}={v}" for k, v in vals.items())
    return "\n".join(out) + "\n"

def ensure_resource(resource: str | os.PathLike) -> Path:
    wanted, req = _resource_settings(), Path(resource).expanduser()
    if req.is_symlink(): raise EnvironmentError(f"REAPER resource directory must not be a symlink: {req}")
    res = req.resolve(); res.mkdir(parents=True, exist_ok=True); ini = res / "reaper.ini"
    if ini.is_symlink(): raise EnvironmentError(f"REAPER resource configuration must not be a symlink: {ini}")
    text = ini.read_text(encoding="utf-8", errors="ignore") if ini.exists() else ""
    try: cfg, _ = _parse_ini_casefold(text)
    except configparser.Error as exc: raise EnvironmentError(f"Invalid {ini}: {exc}; repair it or select a fresh resource directory") from exc
    _seed_plugin_indexes(res); wanted.setdefault("reaper", {})
    if not cfg.has_option("reaper", "vst_scan"): wanted["reaper"]["vst_scan"] = "2"
    if IS_MAC and not IS_LINUX:
        for k in ("clap_path_macos-aarch64", "clap_path_macos-x86_64"):
            if not cfg.has_option("reaper", k): wanted["reaper"][k] = str(res / "UserPlugins/CLAP")
    if resource_ready(res) and all(cfg.get(s, k, fallback=None) == v for s, vals in wanted.items() for k, v in vals.items()): return res
    if IS_MAC and not IS_LINUX: wanted["reaper"].update(_mac_audio_seed(cfg))
    tmpl, fb = (_HEADLESS_INI, _HEADLESS_FALLBACK) if IS_LINUX else (_MAC_INI, _MAC_FALLBACK)
    ini.write_text(_rewrite_ini(text if text.strip() else (tmpl.read_text(encoding="utf-8") if tmpl.exists() else fb), wanted), encoding="utf-8"); return res

def build_command(reaper_bin: str, *reaper_args: str, resource: str | os.PathLike | None = None) -> list[str]:
    cfg = ["-cfgfile", str(Path(resource).expanduser().resolve() / "reaper.ini")] if resource is not None else []
    if IS_MAC: return [reaper_bin, "-newinst", *cfg, *(str(a) for a in reaper_args), "-ApplePersistence", "NO"]
    if not IS_LINUX: raise EnvironmentError("REAPER execution currently supports Linux and macOS")
    cmd = [reaper_bin, *cfg, *(str(a) for a in reaper_args)]
    if not os.environ.get("DISPLAY") and os.environ.get("RAC_NO_XVFB", "0") != "1":
        if miss := [n for n in ("xvfb-run", "Xvfb", "xauth") if not shutil.which(n)]: raise EnvironmentError("Headless REAPER requires " + ", ".join(miss) + "; install xvfb and xauth, then run reacli doctor")
        return ["xvfb-run", "-a", *cmd]
    return cmd
