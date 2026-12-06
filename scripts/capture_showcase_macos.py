from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import time

from rac.environment import resolve_executable
from rac.runner import platform

WINDOWS_SWIFT = """import CoreGraphics
import Foundation
let ws = CGWindowListCopyWindowInfo([.optionOnScreenOnly, .excludeDesktopElements], kCGNullWindowID) as? [[String: Any]] ?? []
let pid = Int(CommandLine.arguments[1])!
for w in ws where (w[kCGWindowOwnerPID as String] as? Int) == pid {
 let info: [String: Any] = ["id":w[kCGWindowNumber as String]!, "name":w[kCGWindowName as String] ?? ""]
 print(String(data: try! JSONSerialization.data(withJSONObject:info), encoding:.utf8)!)
}
"""


def _manifest_file(base: Path, value, label: str) -> Path:
    if not isinstance(value, str) or not value:
        raise ValueError(f"{label} must be a non-empty relative path")
    base = base.resolve()
    raw = base / value
    if any(part.is_symlink() for part in (raw, *raw.parents) if part != base):
        raise ValueError(f"{label} must not traverse a symlink: {value}")
    candidate = raw.resolve()
    if candidate != base and base not in candidate.parents:
        raise ValueError(f"{label} escapes {base}: {value}")
    if not candidate.is_file():
        raise FileNotFoundError(f"{label} is not a file: {candidate}")
    return candidate


def _matches_window_title(title: str, stem: str) -> bool:
    return (title.startswith(stem + " ") or title.startswith(stem + ".rpp ")) and " - REAPER " in title


def _validate_entry(steps: Path, entry: dict) -> tuple[Path, int, int, int | str | None]:
    project = _manifest_file(steps, entry.get("file"), "manifest project")
    tracks, items = entry.get("tracks"), entry.get("items")
    if any(isinstance(value, bool) or not isinstance(value, int) or value < 0 for value in (tracks, items)):
        raise ValueError("manifest tracks/items must be nonnegative integers")
    fx = entry.get("fx_track")
    if fx is not None and fx != "master":
        if isinstance(fx, bool) or not isinstance(fx, int) or fx < 0 or fx >= tracks:
            raise ValueError(f"manifest fx_track={fx!r} out of range for tracks={tracks}")
    return project, tracks, items, fx


def _cache_valid(frames: Path, evidence_path: Path, output_path: Path, entry: dict, rpp_sha: str) -> bool:
    if not (output_path.is_file() and evidence_path.is_file()):
        return False
    old = json.loads(evidence_path.read_text(encoding="utf-8"))
    if old.get("rpp_sha256") != rpp_sha or not old.get("main_window"):
        return False
    for key in ("label", "tracks", "items", "fx_track"):
        if old.get(key) != entry.get(key):
            return False
    if entry.get("fx_track") is not None:
        fx_img = old.get("fx_image")
        if not fx_img:
            return False
        try:
            _manifest_file(frames, fx_img, "cached fx_image")
        except (ValueError, FileNotFoundError):
            return False
    return True


def capture(root: Path, resource_seed: Path | None, limit: int | None) -> None:
    if limit is not None and (isinstance(limit, bool) or not isinstance(limit, int) or limit < 0):
        raise ValueError("limit must be a nonnegative integer")
    root = Path(root).expanduser().resolve()
    steps = root / "steps"
    entries = [
        json.loads(line)
        for line in (steps / "index.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    validated = [(entry, *_validate_entry(steps, entry)) for entry in entries]
    if sys.platform != "darwin":
        raise RuntimeError("This capture helper requires macOS")
    frames = root / "frames"
    frames.mkdir(exist_ok=True)
    resource = root / "capture-resource"
    if not resource.exists():
        seed = Path(resource_seed).expanduser().resolve() if resource_seed else (root / "resource")
        shutil.copytree(seed, resource)
    swift = frames / "windows.swift"
    swift_sha = hashlib.sha256(WINDOWS_SWIFT.encode("utf-8")).hexdigest()
    swift_stamp = frames / "windows.swift.sha256"
    binary = frames / "windows"
    if not binary.exists() or not swift_stamp.is_file() or swift_stamp.read_text(encoding="utf-8").strip() != swift_sha:
        swift.write_text(WINDOWS_SWIFT, encoding="utf-8")
        subprocess.run(["swiftc", str(swift), "-o", str(binary)], check=True)
        swift_stamp.write_text(swift_sha + "\n", encoding="utf-8")
    reaper_exe = resolve_executable(platform.find_reaper())
    captured = 0
    for entry, project, tracks, items, fx in validated:
        stem = project.stem
        output = frames / (stem + ".png")
        evidence = frames / (stem + ".capture.json")
        digest = hashlib.sha256(project.read_bytes()).hexdigest()
        if _cache_valid(frames, evidence, output, entry, digest):
            continue
        if limit is not None and captured >= limit:
            break
        ready, done = frames / (stem + ".ready"), frames / (stem + ".done")
        ready.unlink(missing_ok=True)
        done.unlink(missing_ok=True)
        show_fx = ""
        if fx is not None:
            tr = "reaper.GetMasterTrack(0)" if fx == "master" else f"reaper.GetTrack(0,{fx})"
            show_fx = (
                f'local tr=assert({tr},"Missing fx_track"); '
                'assert(reaper.TrackFX_GetCount(tr)>0,"fx_track has no FX"); '
                "reaper.SetOnlyTrackSelected(tr); reaper.TrackFX_Show(tr,reaper.TrackFX_GetCount(tr)-1,1)"
            )
            if fx == "master":
                show_fx += "; reaper.SetMasterTrackVisibility(1)"
            show_fx += "; reaper.TrackList_AdjustWindows(false); reaper.UpdateArrange()"
        script = frames / (stem + ".lua")
        script.write_text(
            f"""local _, loaded = reaper.EnumProjects(-1, "")
assert(loaded == {json.dumps(str(project))}, "Wrong project loaded")
assert(reaper.CountTracks(0) == {tracks}, "Wrong track count")
assert(reaper.CountMediaItems(0) == {items}, "Wrong item count")
reaper.GetSet_ArrangeView2(0,true,0,0,0,17)
reaper.TrackList_AdjustWindows(false)
reaper.UpdateArrange()
{show_fx}
local started = reaper.time_precise()
local announced = false
local function tick()
 if not announced and reaper.time_precise()-started > 1.5 then
  local f=assert(io.open({json.dumps(str(ready))},"w")); f:write(loaded); f:close()
  announced=true
 end
 local f=io.open({json.dumps(str(done))},"r")
 if f then
  f:close()
  reaper.Main_openProject("noprompt:" .. loaded)
  reaper.Main_OnCommand(40004,0)
  return
 end
 reaper.defer(tick)
end
reaper.defer(tick)
""",
            encoding="utf-8",
        )
        command = platform.build_command(reaper_exe, "-nosplash", str(project), str(script), resource=resource)
        with (frames / (stem + ".log")).open("w", encoding="utf-8") as log:
            proc = subprocess.Popen(command, stdout=log, stderr=subprocess.STDOUT)
            try:
                deadline = time.monotonic() + 25
                while not ready.exists():
                    if proc.poll() is not None or time.monotonic() > deadline:
                        raise RuntimeError(f"{stem}: REAPER did not confirm project readiness; see log")
                    time.sleep(0.1)
                windows = [
                    json.loads(line)
                    for line in subprocess.check_output([str(binary), str(proc.pid)], text=True).splitlines()
                    if line.strip()
                ]
                if windows and all(not w.get("name") for w in windows):
                    raise RuntimeError("Window titles unavailable; grant macOS Screen Recording permission")
                matches = [w for w in windows if _matches_window_title(w.get("name", ""), stem)]
                if len(matches) != 1:
                    raise RuntimeError(f"{stem}: expected one capture window, found {len(matches)}")
                subprocess.run(["screencapture", "-x", "-o", "-l", str(matches[0]["id"]), str(output)], check=True)
                fx_evidence = {}
                if fx is not None:
                    fx_windows = [w for w in windows if w.get("name", "").startswith("FX:")]
                    if len(fx_windows) != 1:
                        raise RuntimeError(f"{stem}: expected one FX window")
                    fx_output = frames / (stem + ".fx.png")
                    subprocess.run(["screencapture", "-x", "-o", "-l", str(fx_windows[0]["id"]), str(fx_output)], check=True)
                    fx_evidence = {"fx_image": fx_output.name, "fx_window_id": fx_windows[0]["id"]}
                evidence.write_text(
                    json.dumps(
                        {
                            **entry,
                            "image": output.name,
                            "rpp_sha256": digest,
                            "loaded_project": ready.read_text(encoding="utf-8"),
                            "pid": proc.pid,
                            "window_id": matches[0]["id"],
                            "main_window": True,
                            **fx_evidence,
                        },
                        indent=2,
                    )
                    + "\n",
                    encoding="utf-8",
                )
                captured += 1
                print(f"{stem}: captured ({captured} this run)", flush=True)
            finally:
                done.touch()
                try:
                    proc.wait(timeout=4)
                except subprocess.TimeoutExpired:
                    proc.terminate()
                    try:
                        proc.wait(timeout=3)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                        proc.wait()
    records = [
        json.loads((frames / (proj.stem + ".capture.json")).read_text(encoding="utf-8"))
        for _, proj, _, _, _ in validated
        if (frames / (proj.stem + ".capture.json")).is_file()
    ]
    (frames / "index.json").write_text(json.dumps(records, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("demo", type=Path)
    parser.add_argument("--resource-seed", type=Path)
    parser.add_argument("--limit", type=int)
    args = parser.parse_args()
    capture(args.demo, args.resource_seed, args.limit)
