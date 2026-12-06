from __future__ import annotations
import argparse, hashlib, json, shutil, subprocess, sys, time
from pathlib import Path
from rac.environment import resolve_executable
from rac.runner import platform

WINDOWS_SWIFT = 'import CoreGraphics\nimport Foundation\nlet ws = CGWindowListCopyWindowInfo([.optionOnScreenOnly, .excludeDesktopElements], kCGNullWindowID) as? [[String: Any]] ?? []\nlet pid = Int(CommandLine.arguments[1])!\nfor w in ws where (w[kCGWindowOwnerPID as String] as? Int) == pid {\n let info: [String: Any] = ["id":w[kCGWindowNumber as String]!, "name":w[kCGWindowName as String] ?? ""]\n print(String(data: try! JSONSerialization.data(withJSONObject:info), encoding:.utf8)!)\n}\n'

def _manifest_file(base: Path, value, label: str) -> Path:
    if not isinstance(value, str) or not value: raise ValueError(f"{label} must be a non-empty relative path")
    base = base.resolve(); raw = base / value
    if any(p.is_symlink() for p in (raw, *raw.parents) if p != base): raise ValueError(f"{label} must not traverse a symlink: {value}")
    cand = raw.resolve()
    if cand != base and base not in cand.parents: raise ValueError(f"{label} escapes {base}: {value}")
    if not cand.is_file(): raise FileNotFoundError(f"{label} is not a file: {cand}")
    return cand

_matches_window_title = lambda title, stem: (title.startswith(stem + " ") or title.startswith(stem + ".rpp ")) and " - REAPER " in title

def _validate_entry(steps: Path, entry: dict) -> tuple[Path, int, int, int | str | None]:
    project, tracks, items, fx = _manifest_file(steps, entry.get("file"), "manifest project"), entry.get("tracks"), entry.get("items"), entry.get("fx_track")
    if any(isinstance(v, bool) or not isinstance(v, int) or v < 0 for v in (tracks, items)): raise ValueError("manifest tracks/items must be nonnegative integers")
    if fx is not None and fx != "master" and (isinstance(fx, bool) or not isinstance(fx, int) or fx < 0 or fx >= tracks): raise ValueError(f"manifest fx_track={fx!r} out of range for tracks={tracks}")
    return project, tracks, items, fx

def _cache_valid(frames: Path, ev_path: Path, out_path: Path, entry: dict, rpp_sha: str) -> bool:
    if not (out_path.is_file() and ev_path.is_file()): return False
    old = json.loads(ev_path.read_text(encoding="utf-8"))
    if old.get("rpp_sha256") != rpp_sha or not old.get("main_window") or any(old.get(k) != entry.get(k) for k in ("label", "tracks", "items", "fx_track")): return False
    if entry.get("fx_track") is not None:
        if not old.get("fx_image"): return False
        try: _manifest_file(frames, old["fx_image"], "cached fx_image")
        except (ValueError, FileNotFoundError): return False
    return True

def capture(root: Path, resource_seed: Path | None, limit: int | None) -> None:
    if limit is not None and (isinstance(limit, bool) or not isinstance(limit, int) or limit < 0): raise ValueError("limit must be a nonnegative integer")
    root = Path(root).expanduser().resolve(); steps = root / "steps"
    validated = [(e, *_validate_entry(steps, e)) for ln in (steps / "index.jsonl").read_text(encoding="utf-8").splitlines() if ln.strip() for e in (json.loads(ln),)]
    if sys.platform != "darwin": raise RuntimeError("This capture helper requires macOS")
    frames, resource = root / "frames", root / "capture-resource"; frames.mkdir(exist_ok=True)
    if not resource.exists(): shutil.copytree(Path(resource_seed).expanduser().resolve() if resource_seed else (root / "resource"), resource)
    swift, stamp, binary, sha = frames / "windows.swift", frames / "windows.swift.sha256", frames / "windows", hashlib.sha256(WINDOWS_SWIFT.encode("utf-8")).hexdigest()
    if not binary.exists() or not stamp.is_file() or stamp.read_text(encoding="utf-8").strip() != sha:
        swift.write_text(WINDOWS_SWIFT, encoding="utf-8"); subprocess.run(["swiftc", str(swift), "-o", str(binary)], check=True); stamp.write_text(sha + "\n", encoding="utf-8")
    reaper_exe, captured = resolve_executable(platform.find_reaper()), 0
    for entry, project, tracks, items, fx in validated:
        stem = project.stem; output, evidence, digest = frames / f"{stem}.png", frames / f"{stem}.capture.json", hashlib.sha256(project.read_bytes()).hexdigest()
        if _cache_valid(frames, evidence, output, entry, digest): continue
        if limit is not None and captured >= limit: break
        ready, done = frames / f"{stem}.ready", frames / f"{stem}.done"; ready.unlink(missing_ok=True); done.unlink(missing_ok=True)
        tr_expr = "reaper.GetMasterTrack(0)" if fx == "master" else f"reaper.GetTrack(0,{fx})"
        show_fx = f'local tr=assert({tr_expr},"Missing fx_track"); assert(reaper.TrackFX_GetCount(tr)>0,"fx_track has no FX"); reaper.SetOnlyTrackSelected(tr); reaper.TrackFX_Show(tr,reaper.TrackFX_GetCount(tr)-1,1)' + ("; reaper.SetMasterTrackVisibility(1)" if fx == "master" else "") + "; reaper.TrackList_AdjustWindows(false); reaper.UpdateArrange()" if fx is not None else ""
        script = frames / f"{stem}.lua"
        script.write_text(f'local _, loaded = reaper.EnumProjects(-1, "")\nassert(loaded == {json.dumps(str(project))}, "Wrong project loaded")\nassert(reaper.CountTracks(0) == {tracks}, "Wrong track count")\nassert(reaper.CountMediaItems(0) == {items}, "Wrong item count")\nreaper.GetSet_ArrangeView2(0,true,0,0,0,17); reaper.TrackList_AdjustWindows(false); reaper.UpdateArrange()\n{show_fx}\nlocal started, announced = reaper.time_precise(), false\nlocal function tick()\n if not announced and reaper.time_precise()-started > 1.5 then local f=assert(io.open({json.dumps(str(ready))},"w")); f:write(loaded); f:close(); announced=true end\n local f=io.open({json.dumps(str(done))},"r"); if f then f:close(); reaper.Main_openProject("noprompt:" .. loaded); reaper.Main_OnCommand(40004,0); return end\n reaper.defer(tick)\nend\nreaper.defer(tick)\n', encoding="utf-8")
        with (frames / f"{stem}.log").open("w", encoding="utf-8") as log:
            proc = subprocess.Popen(platform.build_command(reaper_exe, "-nosplash", str(project), str(script), resource=resource), stdout=log, stderr=subprocess.STDOUT)
            try:
                deadline = time.monotonic() + 25
                while not ready.exists():
                    if proc.poll() is not None or time.monotonic() > deadline: raise RuntimeError(f"{stem}: REAPER did not confirm project readiness; see log")
                    time.sleep(0.1)
                windows = [json.loads(ln) for ln in subprocess.check_output([str(binary), str(proc.pid)], text=True).splitlines() if ln.strip()]
                if windows and all(not w.get("name") for w in windows): raise RuntimeError("Window titles unavailable; grant macOS Screen Recording permission")
                matches = [w for w in windows if _matches_window_title(w.get("name", ""), stem)]
                if len(matches) != 1: raise RuntimeError(f"{stem}: expected one capture window, found {len(matches)}")
                subprocess.run(["screencapture", "-x", "-o", "-l", str(matches[0]["id"]), str(output)], check=True)
                fx_ev = {}
                if fx is not None:
                    fx_w = [w for w in windows if w.get("name", "").startswith("FX:")]
                    if len(fx_w) != 1: raise RuntimeError(f"{stem}: expected one FX window")
                    fx_out = frames / f"{stem}.fx.png"; subprocess.run(["screencapture", "-x", "-o", "-l", str(fx_w[0]["id"]), str(fx_out)], check=True)
                    fx_ev = {"fx_image": fx_out.name, "fx_window_id": fx_w[0]["id"]}
                evidence.write_text(json.dumps({**entry, "image": output.name, "rpp_sha256": digest, "loaded_project": ready.read_text(encoding="utf-8"), "pid": proc.pid, "window_id": matches[0]["id"], "main_window": True, **fx_ev}, indent=2) + "\n", encoding="utf-8")
                captured += 1; print(f"{stem}: captured ({captured} this run)", flush=True)
            finally:
                done.touch()
                try: proc.wait(timeout=4)
                except subprocess.TimeoutExpired:
                    proc.terminate()
                    try: proc.wait(timeout=3)
                    except subprocess.TimeoutExpired: proc.kill(); proc.wait()
    (frames / "index.json").write_text(json.dumps([json.loads((frames / f"{p.stem}.capture.json").read_text(encoding="utf-8")) for _, p, _, _, _ in validated if (frames / f"{p.stem}.capture.json").is_file()], indent=2) + "\n", encoding="utf-8")

if __name__ == "__main__":
    p = argparse.ArgumentParser(); p.add_argument("demo", type=Path); p.add_argument("--resource-seed", type=Path); p.add_argument("--limit", type=int)
    a = p.parse_args(); capture(a.demo, a.resource_seed, a.limit)
