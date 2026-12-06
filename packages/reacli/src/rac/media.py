from __future__ import annotations
from dataclasses import dataclass
import hashlib, json, math, os, shutil, subprocess, time
from pathlib import Path, PureWindowsPath
from typing import Any

MAX_AUDIO_DECODE_BYTES = 256 * 1024 * 1024
class MediaError(RuntimeError):
    def __init__(self, code, message, manifest_path=None): super().__init__(message); self.code, self.manifest_path = code, manifest_path
@dataclass
class AudioData: samples: Any; sample_rate: int; metadata: dict
@dataclass
class MediaResult: path: Path; manifest_path: Path; metadata: dict; proof: Any = None

_is_int = lambda v: isinstance(v, int) and not isinstance(v, bool)
_is_fin = lambda v: not isinstance(v, bool) and isinstance(v, (int, float)) and math.isfinite(float(v))
_write = lambda p, d: p.write_text(json.dumps(d, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

def _audio():
    try: import numpy as np, soundfile as sf; return np, sf
    except ImportError as exc: raise MediaError("missing_dependency", "Install reacli[audio] to use audio interfaces") from exc

def _hash(path):
    h = hashlib.sha256()
    with Path(path).expanduser().open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""): h.update(chunk)
    return h.hexdigest()

def _versions():
    import rac, reaper_parser; meta = reaper_parser.schema.load()["meta"]
    return {"rac": rac.__version__, "parser": reaper_parser.__version__, "schema": meta["schema_version"], "schema_sha256": meta["schema_sha256"]}

def _resolve(value, project=None, path_map=None):
    if not (raw_val := str(value)).strip(): raise MediaError("missing_media", "Empty media reference")
    text, matches = raw_val.replace("\\", "/"), []
    for old, new in (path_map or {}).items():
        if not (raw_old := str(old)): raise MediaError("invalid_path_map", "Empty path_map prefix is not allowed")
        if not (prefix := raw_old.replace("\\", "/").rstrip("/")): raise MediaError("invalid_path_map", f"Filesystem root path_map prefix is not allowed: {old!r}")
        if text == prefix or text.startswith(prefix + "/"): matches.append(Path(new).expanduser() / text[len(prefix):].lstrip("/"))
    if len(matches) > 1: raise MediaError("ambiguous_media", f"Multiple mappings match {value}")
    if matches: path = matches[0]
    else:
        path = Path(text).expanduser()
        if PureWindowsPath(raw_val).is_absolute() and not path.is_absolute(): raise MediaError("missing_media", f"Foreign absolute path requires an explicit mapping: {value}")
        if not path.is_absolute():
            if project is None: raise MediaError("missing_project", "A project path is required for relative media")
            path = Path(project).expanduser().resolve().parent / path
    if not (path := path.expanduser().resolve()).is_file(): raise MediaError("missing_media", f"Media does not exist: {path}")
    return path

def read_source(source, *, project=None, path_map=None) -> AudioData:
    ids, level, lineage = {}, "source", None
    if isinstance(source, MediaResult): level, lineage, source = source.metadata.get("level", "source"), str(source.manifest_path), source.path
    elif hasattr(source, "document"):
        project, tracks = project or source.document.source_path, source.document.project.tracks
        if hasattr(source, "takes") and not hasattr(source, "source"):
            ids = {"item_guid": getattr(source, "guid", None)}
            if tr := next((t for t in tracks if any(it.node is source.node for it in t.items)), None): ids["track_guid"] = tr.guid
            if (tk := next((t for t in source.takes if getattr(t, "selected", False)), source.takes[0] if source.takes else None)) is None: raise MediaError("missing_media", "Item has no takes")
            ids["take_guid"], source = getattr(tk, "guid", None), tk.source
        else:
            ids = {"take_guid": getattr(source, "guid", None)}
            for tr in tracks:
                if it := next((x for x in tr.items if x.node is source.node), None): ids.update(track_guid=tr.guid, item_guid=it.guid); break
            source = source.source if hasattr(source, "source") else source
        if source is None or source.type in {"MIDI", "SECTION", "RPP_PROJECT"}: raise MediaError("unsupported_source", "This source requires host interpretation")
        if source.file_path is None: raise MediaError("missing_media", "Source has no FILE reference")
        source = source.file_path
    path, (_, sf) = _resolve(source, project, path_map), _audio()
    try:
        info = sf.info(path)
        if info.samplerate <= 0 or info.channels <= 0: raise MediaError("decode_failed", f"Invalid audio header in {path}")
        if info.frames * info.channels * 4 > MAX_AUDIO_DECODE_BYTES: raise MediaError("audio_too_large", f"Decoded audio exceeds the {MAX_AUDIO_DECODE_BYTES} byte safety limit")
        samples, sr = sf.read(path, dtype="float32", always_2d=True)
    except MediaError: raise
    except (OSError, RuntimeError, ValueError) as exc: raise MediaError("decode_failed", str(exc)) from exc
    if sr <= 0: raise MediaError("decode_failed", f"Non-positive sample rate: {sr}")
    pp = Path(project).expanduser() if project is not None else None
    return AudioData(samples, sr, {"level": level, "path": str(path), "sha256": _hash(path), "sample_rate": sr, "channels": samples.shape[1], "frames": len(samples), "dtype": "float32", "layout": "frames,channels", "time_range": [0, len(samples) / sr], "identifiers": ids, "project_sha256": _hash(pp) if pp and pp.is_file() else None, "lineage": lineage, "versions": _versions()})

def _prepare(project, work_dir, path_map, seed_resource=None):
    from rac.rpp import parse; from rac.rpp.patch import set_value; from rac.runner.pool import PLUGIN_CACHE_FILES, _reject_tree_symlinks
    original, raw_work = Path(project).expanduser().resolve(), Path(work_dir).expanduser()
    if not original.is_file(): raise MediaError("missing_project", str(original))
    if raw_work.is_symlink(): raise ValueError(f"work_dir must not be a symlink: {raw_work}")
    root = raw_work.resolve(); root.mkdir(parents=True, exist_ok=False)
    if (raw_seed := (seed_resource if seed_resource is not None else os.environ.get("RAC_REAPER_RESOURCE"))) and (src := Path(raw_seed).expanduser()).is_dir() and not src.is_symlink():
        _reject_tree_symlinks(src, "resource"); (root / "resource").mkdir(parents=True, exist_ok=True)
        for name in PLUGIN_CACHE_FILES:
            if (cand := src / name).is_file() and not cand.is_symlink(): shutil.copy2(cand, root / "resource" / name)
        if (fx := src / "Effects").is_dir() and not fx.is_symlink() and not (root / "resource/Effects").exists(): shutil.copytree(fx, root / "resource/Effects")
    manifest = {"input_project": {"path": str(original), "sha256": _hash(original)}, "media": [], "versions": _versions(), "checks": {"structure": False, "fields": False, "host": False, "audio": False}, "status": "running"}
    _write(root / "manifest.json", manifest)
    try:
        doc = parse(original)
        for chunk in doc.root.iter_chunks("SOURCE"):
            for line in chunk.find_lines("FILE"):
                if not line.values: raise MediaError("missing_media", "Empty FILE reference")
                p = _resolve(line.values[0], original, path_map); manifest["media"].append({"path": str(p), "sha256": _hash(p)}); set_value(doc, line, 0, str(p))
        clone = doc.save(root / "input.rpp"); manifest["checks"]["structure"] = True; _write(root / "manifest.json", manifest); return root, clone, manifest
    except Exception as exc: raise _failure(root, manifest, exc) from exc

def _script(path, body):
    from rac.luagen.generator import BODY_PAT, validate; from rac.resources import read_text
    text, count = BODY_PAT.subn(lambda _: "local function body()\n" + body + "\nend", read_text("lua/entry.lua"))
    if count != 1: raise MediaError("template_error", "entry.lua body boundary missing")
    path.write_text(text, encoding="utf-8"); validate(path); return path

def _run(root, clone, body, save_as, reaper_bin, timeout):
    from rac.runner import run
    proof = run(clone, _script(root / "operation.lua", body), save_as=save_as, resource=root / "resource", run_root=root / "runs", state_dir=root / "state", reaper_bin=reaper_bin, timeout=timeout)
    _write(root / "proof.json", proof.to_dict())
    if not proof.ok: raise MediaError(proof.reason_code, str(proof.error), root / "manifest.json")
    if not isinstance(proof.result, dict) or not proof.result.get("ok"): raise MediaError("operation_failed", str(proof.result), root / "manifest.json")
    if not save_as.is_file(): raise MediaError("save_failed", "Host did not save output", root / "manifest.json")
    return proof

def _failure(root, manifest, exc):
    code = exc.code if isinstance(exc, MediaError) else "timeout" if isinstance(exc, (subprocess.TimeoutExpired, TimeoutError)) else "operation_failed"
    manifest.update(status="error", error={"code": code, "message": str(exc)}); _write(root / "manifest.json", manifest); return MediaError(code, str(exc), root / "manifest.json")

def render(project, *, work_dir, sample_rate=48000, channels=2, time_range=None, tail_seconds=0, track_guids=None, path_map=None, reaper_bin=None, resource=None, timeout=60) -> MediaResult:
    from rac.environment import resolve_executable, run_bounded; from rac.luagen.generator import _lua_literal as lua; from rac.runner import platform
    _audio()
    if not _is_int(sample_rate) or sample_rate <= 0 or not _is_int(channels) or channels < 1: raise ValueError("Positive integer sample rate and channel count required")
    if not _is_fin(tail_seconds) or tail_seconds < 0 or not _is_fin(timeout) or timeout <= 0: raise ValueError("Invalid tail or timeout")
    if time_range is not None and (len(time_range) != 2 or not all(_is_fin(v) for v in time_range) or not 0 <= time_range[0] < time_range[1]): raise ValueError("Invalid time range")
    if track_guids is not None and (not track_guids or len(set(track_guids)) != len(track_guids)): raise ValueError("Track GUIDs must be nonempty and unique")
    deadline, (root, clone, manifest) = time.monotonic() + float(timeout), _prepare(project, work_dir, path_map, seed_resource=resource)
    try:
        output, saved = root / "rendered.wav", root / "render.rpp"
        config = {"RENDER_SETTINGS": 0, "RENDER_SRATE": sample_rate, "RENDER_CHANNELS": channels, "RENDER_BOUNDSFLAG": 0 if time_range else 1, "RENDER_TAILFLAG": 1 if tail_seconds else 0, "RENDER_TAILMS": tail_seconds * 1000, "RENDER_DITHER": 0, "RENDER_NORMALIZE": 0, "RENDER_ADDTOPROJ": 0, **({"RENDER_STARTPOS": time_range[0], "RENDER_ENDPOS": time_range[1]} if time_range else {})}
        body = (f'local tracks,edges,sel,plugins,wanted={{}},{{}},{{}},{{}},{lua(track_guids)}\n'
            'for i=0,reaper.CountTracks(0)-1 do local tr=reaper.GetTrack(0,i); tracks[i+1]=tr; edges[tr]={}; for fx=0,reaper.TrackFX_GetCount(tr)-1 do local _,n=reaper.TrackFX_GetFXName(tr,fx,""); plugins[#plugins+1]={track=reaper.GetTrackGUID(tr),name=n,offline=reaper.TrackFX_GetOffline(tr,fx),guid=reaper.TrackFX_GetFXGUID(tr,fx),version="unavailable"} end end\n'
            'for _,tr in ipairs(tracks) do local p=reaper.GetParentTrack(tr); if p then edges[tr][p]=true;edges[p][tr]=true end; for j=0,reaper.GetTrackNumSends(tr,0)-1 do local d=reaper.GetTrackSendInfo_Value(tr,0,j,"P_DESTTRACK"); if d and edges[d] then edges[tr][d]=true;edges[d][tr]=true end end end\n'
            'if wanted then for _,g in ipairs(wanted) do local ok=false; for _,tr in ipairs(tracks) do if reaper.GetTrackGUID(tr)==g then sel[tr]=true;ok=true end end; if not ok then error("Unknown track GUID: "..g) end end; local ch=true; while ch do ch=false; for tr in pairs(sel) do for adj in pairs(edges[tr]) do if not sel[adj] then sel[adj]=true;ch=true end end end end; for _,tr in ipairs(tracks) do if not sel[tr] then reaper.SetMediaTrackInfo_Value(tr,"B_MUTE",1) end end else for _,tr in ipairs(tracks) do sel[tr]=true end end\n'
            'local inc={}; for _,tr in ipairs(tracks) do if sel[tr] then inc[#inc+1]=reaper.GetTrackGUID(tr) end end\n'
            + "".join(f"reaper.GetSetProjectInfo(0,{lua(k)},{lua(v)},true); assert(math.abs(reaper.GetSetProjectInfo(0,{lua(k)},0,false)-{lua(v)})<1e-6,'Render setting readback failed: {k}')\n" for k, v in config.items())
            + "".join(f"reaper.GetSetProjectInfo_String(0,{lua(k)},{lua(v)},true)\n" for k, v in {"RENDER_FILE": str(root), "RENDER_PATTERN": "rendered", "RENDER_FORMAT": "ZXZhdxAAAA=="}.items())
            + "RUN.result={ok=true,host=reaper.GetAppVersion(),tracks=inc,plugins=plugins}\n")
        proof = _run(root, clone, body, saved, reaper_bin, max(0.5, deadline - time.monotonic())); manifest["checks"]["host"] = True
        if (rem := deadline - time.monotonic()) <= 0: raise TimeoutError("Render timeout budget exhausted before -renderproject stage")
        cmd = platform.build_command(resolve_executable(platform.find_reaper(reaper_bin)), "-renderproject", str(saved), "-nosplash", "-ignoreerrors", resource=root / "resource")
        try: proc = run_bounded(cmd, timeout=rem)
        except subprocess.TimeoutExpired as exc: (root / "render.log").write_text("Timed out: " + str(exc), encoding="utf-8"); raise
        (root / "render.log").write_text(proc.stdout + proc.stderr, encoding="utf-8")
        if proc.returncode: raise MediaError("render_failed", f"REAPER exited {proc.returncode}")
        if not output.is_file(): raise MediaError("output_missing", "REAPER produced no rendered.wav")
        audio, (np, _) = read_source(output), _audio()
        if audio.sample_rate != sample_rate or audio.samples.shape[1] != channels or not len(audio.samples) or not np.isfinite(audio.samples).all(): raise MediaError("audio_invalid", "Rendered rate/channels/sample data do not match request")
        if time_range and abs(len(audio.samples) / sample_rate - (time_range[1] - time_range[0] + tail_seconds)) > max(0.02, 2 / sample_rate): raise MediaError("audio_invalid", "Rendered duration differs from requested range and tail")
        metadata = {**audio.metadata, "level": "rendered", "time_range": list(time_range) if time_range else [0, len(audio.samples) / sample_rate], "tail_seconds": tail_seconds, "scope": "dependency-component-through-master" if track_guids else "master", "requested_tracks": track_guids, "included_tracks": proof.result["tracks"]}
        manifest.update(status="ok", output=metadata, host=proof.result["host"], plugins=proof.result["plugins"], render_config=config, proof="proof.json"); manifest["checks"].update(fields=True, audio=True); _write(root / "manifest.json", manifest)
        return MediaResult(output, root / "manifest.json", metadata, proof)
    except Exception as exc: raise _failure(root, manifest, exc) from exc

def import_audio(project, audio, *, work_dir, name="Processed audio", position=0, path_map=None, reaper_bin=None, resource=None, timeout=60) -> MediaResult:
    from rac.luagen.generator import _lua_literal as lua; from rac.rpp import parse
    if not _is_fin(position) or position < 0: raise ValueError("Position must be finite and nonnegative")
    if not _is_fin(timeout) or timeout <= 0: raise ValueError("Timeout must be finite and positive")
    data = read_source(audio, project=project, path_map=path_map); path, (np, _) = Path(data.metadata["path"]), _audio()
    if not len(data.samples) or not np.isfinite(data.samples).all(): raise MediaError("audio_invalid", "Cannot import empty or nonfinite audio")
    root, clone, manifest = _prepare(project, work_dir, path_map, seed_resource=resource)
    try:
        saved, dur = root / "saved.rpp", len(data.samples) / data.sample_rate
        body = (f'local idx=reaper.CountTracks(0); reaper.InsertTrackAtIndex(idx,true); local tr=reaper.GetTrack(0,idx); assert(tr,"Track creation failed"); reaper.GetSetMediaTrackInfo_String(tr,"P_NAME",{lua(name)},true)\n'
            f'local it=reaper.AddMediaItemToTrack(tr); local tk=reaper.AddTakeToMediaItem(it); local src=reaper.PCM_Source_CreateFromFile({lua(str(path))}); assert(src,"Media source could not be loaded"); reaper.SetMediaItemTake_Source(tk,src)\n'
            f'for k,v in pairs({{D_FADEINLEN=0,D_FADEOUTLEN=0,D_FADEINLEN_AUTO=-1,D_FADEOUTLEN_AUTO=-1,D_POSITION={lua(position)},D_LENGTH={lua(dur)}}}) do reaper.SetMediaItemInfo_Value(it,k,v) end\n'
            'local _,ig=reaper.GetSetMediaItemInfo_String(it,"GUID","",false); local _,tg=reaper.GetSetMediaItemTakeInfo_String(tk,"GUID","",false); RUN.result={ok=true,host=reaper.GetAppVersion(),track_guid=reaper.GetTrackGUID(tr),item_guid=ig,take_guid=tg}\n')
        proof = _run(root, clone, body, saved, reaper_bin, timeout); tracks = [t for t in parse(saved).project.tracks if t.guid == proof.result["track_guid"]]
        if len(tracks) != 1 or tracks[0].name != name or len(tracks[0].items) != 1 or not tracks[0].items[0].takes: raise MediaError("verification_failed", "Saved track or take structure differs")
        item, take = tracks[0].items[0], tracks[0].items[0].takes[0]
        if item.position is None or item.length is None or abs(item.position - position) > 1e-8 or abs(item.length - dur) > 1e-6: raise MediaError("verification_failed", "Saved timing differs")
        if take.source is None or take.source.file_path is None or _resolve(take.source.file_path, saved, path_map) != path: raise MediaError("verification_failed", "Saved media reference differs")
        metadata = {"level": "project", "path": str(saved), "sha256": _hash(saved), "track_guid": tracks[0].guid, "item_guid": item.guid, "take_guid": take.guid, "time_range": [position, position + item.length]}
        manifest.update(status="ok", output=metadata, imported_audio=data.metadata, proof="proof.json", host=proof.result["host"]); manifest["checks"].update(fields=True, host=True, audio=True); _write(root / "manifest.json", manifest)
        return MediaResult(saved, root / "manifest.json", metadata, proof)
    except Exception as exc: raise _failure(root, manifest, exc) from exc
