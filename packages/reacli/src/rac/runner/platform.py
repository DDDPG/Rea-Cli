from __future__ import annotations

import configparser
import os
from pathlib import Path
import shutil
import sys

from rac.environment import EnvironmentError

IS_MAC = sys.platform == "darwin"
IS_LINUX = sys.platform.startswith("linux")

_MAC_CANDIDATES = [
    "/Applications/REAPER.app/Contents/MacOS/REAPER",
    str(Path.home() / "Applications/REAPER.app/Contents/MacOS/REAPER"),
]
_LINUX_CANDIDATES = [
    "reaper",
    "/opt/REAPER/reaper",
    "/usr/local/bin/reaper",
    str(Path.home() / "opt/REAPER/reaper"),
]

_HEADLESS_INI = Path(__file__).resolve().parent / "assets" / "reaper_headless.ini"
_HEADLESS_FALLBACK = "[audioconfig]\naudiodev=dummy\nmode=0\n\n[reaper]\naudiocfgopen=0\n"
_MAC_INI = _HEADLESS_INI.with_name("reaper_macos.ini")
_MAC_FALLBACK = "[reaper]\naudiocfgopen=0\n"
_MAC_AUDIO_KEYS = (
    "coreaudioindevnew",
    "coreaudiooutdevnew",
    "coreaudiosrate",
    "coreaudiosrateuse",
    "coreaudiobs",
    "coreaudiobsuse",
    "coreaudioignorereset",
    "coreaudioignprojsr",
)
_LINUX_CACHE_NAMES = ("reaper-vstplugins64.ini", "reaper-vstplugins_arm64.ini", "reaper-jsfx.ini")


def _parse_ini_casefold(text: str) -> tuple[configparser.ConfigParser, dict[str, list[dict[str, str]]]]:
    normalized = []
    blocks: dict[str, list[dict[str, str]]] = {}
    current_block = None
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("[") and stripped.endswith("]"):
            sec = stripped[1:-1].strip().lower()
            current_block = {}
            blocks.setdefault(sec, []).append(current_block)
            normalized.append(f"[{sec}]")
        else:
            if current_block is not None and "=" in stripped and not stripped.startswith((";", "#")):
                k, v = stripped.split("=", 1)
                current_block[k.strip().lower()] = v.strip()
            normalized.append(line)
    config = configparser.ConfigParser(interpolation=None, strict=False)
    if text.strip():
        config.read_string("\n".join(normalized))
    return config, blocks


def _mac_audio_configured(config: configparser.ConfigParser) -> bool:
    return bool(config.get("reaper", "coreaudiooutdevnew", fallback="").strip())


def _mac_audio_seed(config: configparser.ConfigParser) -> dict[str, str]:
    if _mac_audio_configured(config):
        return {}
    source = Path.home() / "Library/Application Support/REAPER/reaper.ini"
    try:
        raw = source.read_text(encoding="utf-8") if source.exists() else ""
        native, _ = _parse_ini_casefold(raw)
    except (configparser.Error, OSError, UnicodeError) as exc:
        raise EnvironmentError(f"Cannot read CoreAudio configuration from {source}: {exc}") from exc
    if not _mac_audio_configured(native):
        raise EnvironmentError(
            "macOS REAPER needs an initialized CoreAudio output selection. "
            "Launch REAPER once, choose an output in Preferences > Audio > Device, "
            "then run reacli init again; or supply --resource with an initialized reaper.ini. "
            "Only CoreAudio options are copied into the dedicated automation resource."
        )
    return {
        key: native.get("reaper", key)
        for key in _MAC_AUDIO_KEYS
        if native.has_option("reaper", key) and not config.get("reaper", key, fallback="").strip()
    }


def _resource_settings() -> dict[str, dict[str, str]]:
    if IS_LINUX:
        return {"audioconfig": {"audiodev": "dummy", "mode": "0"}, "reaper": {"audiocfgopen": "0"}}
    if IS_MAC:
        return {"reaper": {"audiocfgopen": "0"}}
    raise EnvironmentError("REAPER execution currently supports Linux and macOS")


def find_reaper(reaper_bin: str | None = None) -> str:
    if reaper_bin:
        return reaper_bin
    env = os.environ.get("RAC_REAPER_BIN")
    if env:
        return env
    for c in _MAC_CANDIDATES if IS_MAC else _LINUX_CANDIDATES:
        if Path(c).exists() or shutil.which(c):
            return c
    raise FileNotFoundError("REAPER binary not found; set RAC_REAPER_BIN")


def resource_dir(explicit: str | os.PathLike | None = None) -> Path | None:
    if explicit:
        return Path(explicit).expanduser().resolve()
    env = os.environ.get("RAC_REAPER_RESOURCE") or os.environ.get("RAC_RESOURCE_DIR")
    if env:
        return Path(env).expanduser().resolve()
    if IS_LINUX:
        cache = Path(os.environ.get("XDG_CACHE_HOME", str(Path.home() / ".cache")))
        return cache.expanduser().resolve() / "reacli" / "reaper"
    if IS_MAC:
        return Path.home() / "Library" / "Caches" / "reacli" / "reaper"
    return None


def resource_ready(resource: str | os.PathLike) -> bool:
    requested = Path(resource).expanduser()
    if requested.is_symlink() or (requested / "reaper.ini").is_symlink():
        return False
    ini_path = Path(resource) / "reaper.ini"
    if not ini_path.is_file():
        return False
    try:
        config, blocks = _parse_ini_casefold(ini_path.read_text(encoding="utf-8"))
        for section, settings in _resource_settings().items():
            sec_blocks = blocks.get(section, [])
            if not sec_blocks:
                return False
            for blk in sec_blocks:
                for key, value in settings.items():
                    if blk.get(key) != value:
                        return False
        return not IS_MAC or IS_LINUX or _mac_audio_configured(config)
    except (configparser.Error, OSError, UnicodeError):
        return False


def _seed_plugin_indexes(resource: Path) -> None:
    if IS_MAC and not IS_LINUX:
        native = Path.home() / "Library/Application Support/REAPER"
        for name in ("reaper-vstplugins_arm64.ini", "reaper-vstplugins64.ini"):
            source, target = native / name, resource / name
            if source.is_file() and not source.is_symlink() and not target.exists():
                shutil.copyfile(source, target)
    elif IS_LINUX:
        candidates = []
        for env_key in ("RAC_REAPER_RESOURCE", "RAC_RESOURCE_DIR"):
            val = os.environ.get(env_key)
            if val:
                candidates.append(Path(val).expanduser())
        cache = Path(os.environ.get("XDG_CACHE_HOME", str(Path.home() / ".cache"))).expanduser() / "reacli" / "reaper"
        candidates.extend([cache, Path.home() / ".config/REAPER", Path("/opt/reaper_env/resource")])
        for base in candidates:
            if not base.is_dir() or base.is_symlink():
                continue
            try:
                if base.resolve() == resource.resolve():
                    continue
            except OSError:
                continue
            for name in _LINUX_CACHE_NAMES:
                source, target = base / name, resource / name
                if source.is_file() and not source.is_symlink() and not target.exists():
                    shutil.copyfile(source, target)


def _rewrite_ini(text: str, wanted: dict[str, dict[str, str]]) -> str:
    output = []
    seen_sections = set()
    section = ""
    seen_keys = set()

    def flush():
        for key, value in wanted.get(section, {}).items():
            if key not in seen_keys:
                output.append(f"{key}={value}")

    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("[") and stripped.endswith("]"):
            flush()
            section = stripped[1:-1].strip().lower()
            seen_keys = set()
            seen_sections.add(section)
        elif "=" in stripped and not stripped.startswith((";", "#")):
            key = stripped.split("=", 1)[0].strip().lower()
            if key in wanted.get(section, {}):
                line = f"{key}={wanted[section][key]}"
                seen_keys.add(key)
        output.append(line)
    flush()
    for sec, values in wanted.items():
        if sec not in seen_sections:
            output.append(f"[{sec}]")
            output.extend(f"{key}={value}" for key, value in values.items())
    return "\n".join(output) + "\n"


def ensure_resource(resource: str | os.PathLike) -> Path:
    wanted = _resource_settings()
    requested = Path(resource).expanduser()
    if requested.is_symlink():
        raise EnvironmentError(f"REAPER resource directory must not be a symlink: {requested}")
    resource = requested.resolve()
    resource.mkdir(parents=True, exist_ok=True)
    ini = resource / "reaper.ini"
    if ini.is_symlink():
        raise EnvironmentError(f"REAPER resource configuration must not be a symlink: {ini}")
    text = ini.read_text(encoding="utf-8", errors="ignore") if ini.exists() else ""
    try:
        config, _ = _parse_ini_casefold(text)
    except configparser.Error as exc:
        raise EnvironmentError(f"Invalid {ini}: {exc}; repair it or select a fresh resource directory") from exc
    _seed_plugin_indexes(resource)
    wanted.setdefault("reaper", {})
    if not config.has_option("reaper", "vst_scan"):
        wanted["reaper"]["vst_scan"] = "2"
    if IS_MAC and not IS_LINUX:
        for key in ("clap_path_macos-aarch64", "clap_path_macos-x86_64"):
            if not config.has_option("reaper", key):
                wanted["reaper"][key] = str(resource / "UserPlugins" / "CLAP")
    if resource_ready(resource) and all(
        config.get(section, key, fallback=None) == value
        for section, values in wanted.items()
        for key, value in values.items()
    ):
        return resource
    if IS_MAC and not IS_LINUX:
        wanted["reaper"].update(_mac_audio_seed(config))
    if not text.strip():
        template = _HEADLESS_INI if IS_LINUX else _MAC_INI
        fallback = _HEADLESS_FALLBACK if IS_LINUX else _MAC_FALLBACK
        base_text = template.read_text(encoding="utf-8") if template.exists() else fallback
        ini.write_text(_rewrite_ini(base_text, wanted), encoding="utf-8")
    else:
        ini.write_text(_rewrite_ini(text, wanted), encoding="utf-8")
    return resource


def build_command(reaper_bin: str, *reaper_args: str, resource: str | os.PathLike | None = None) -> list[str]:
    args = [str(a) for a in reaper_args]
    if IS_MAC:
        args += ["-ApplePersistence", "NO"]
        if resource is not None:
            return [reaper_bin, "-newinst", "-cfgfile", str(Path(resource).expanduser().resolve() / "reaper.ini"), *args]
        return [reaper_bin, "-newinst", *args]
    if not IS_LINUX:
        raise EnvironmentError("REAPER execution currently supports Linux and macOS")
    cmd = [reaper_bin]
    if resource is not None:
        cmd += ["-cfgfile", str(Path(resource).expanduser().resolve() / "reaper.ini")]
    cmd += args
    headless = not os.environ.get("DISPLAY") and os.environ.get("RAC_NO_XVFB", "0") != "1"
    if headless:
        missing = [name for name in ("xvfb-run", "Xvfb", "xauth") if not shutil.which(name)]
        if missing:
            raise EnvironmentError(
                "Headless REAPER requires " + ", ".join(missing) + "; install xvfb and xauth, then run reacli doctor"
            )
        return ["xvfb-run", "-a", *cmd]
    return cmd
