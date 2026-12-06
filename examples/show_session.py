from __future__ import annotations
import argparse, json, time
from pathlib import Path
from rac.environment import resolve_executable, run_bounded
from rac.luagen import generate, validate
from rac.resources import read_text
from rac.rpp import emit, parse, patch
from rac.runner import platform, run
from rac.verify import expect, expect_audio

NAMES = ["01 RHYTHM / folder", "02 Pulse", "03 Ticks", "04 Bass", "05 Chords / two takes", "06 Melody", "07 Parallel bus"]

def _normalize_checkpoints(checkpoints: dict[int, str | list[str]] | None) -> dict[int, list[str]]:
    out: dict[int, list[str]] = {}
    for index, val in (checkpoints or {}).items():
        out.setdefault(index, []).extend([val] if isinstance(val, str) else list(val))
    return out

def compose(script: Path, root: Path, section: str, checkpoints: dict[int, str | list[str]] | None = None) -> None:
    custom, anchor, end_marker = Path(__file__).with_name("show_session.lua").read_text(encoding="utf-8"), "local ok, err = pcall(body)", "  RUN.result = RUN.result or { ok = true }"
    source = script.read_text(encoding="utf-8")
    if source.count(anchor) != 1: raise RuntimeError("rac entry template changed; review demo composition")
    source, grouped = source.replace("local function body()", "local demo_checkpoint\nlocal function body()", 1), _normalize_checkpoints(checkpoints)
    for index in sorted(grouped):
        calls, op_anchor = "".join(f"  demo_checkpoint({json.dumps(lbl)})\n" for lbl in grouped[index]), f"  local r_{index} = "
        if source.count(op_anchor) == 1: source = source.replace(op_anchor, calls + op_anchor, 1)
        elif source.count(end_marker) == 1 and (index == 0 or f"  local r_{index - 1} = " in source): source = source.replace(end_marker, calls + end_marker, 1)
        else: raise RuntimeError(f"rac operation template changed; checkpoint index={index} missing")
    ext = f"local DEMO_STEPS = {'true' if grouped else 'false'}\nlocal DEMO_ROOT = {json.dumps(str(root), ensure_ascii=False)}\n{custom}\nlocal generated_body = body\nbody = function()\n generated_body()\n for k in pairs(RUN.result or {{}}) do assert(not k:match(\"_error$\"), k) end\n" + (' demo_checkpoint("melody-complete")\n build_details()\n build_effects()\n demo_checkpoint("finished-session")\n' if section == "build" else "") + f" inspect_demo()\nend\n{anchor}"
    script.write_text(source.replace(anchor, ext, 1), encoding="utf-8"); validate(script)

def verify(proof) -> None:
    if not proof.ok: raise RuntimeError(json.dumps(proof.to_dict(), ensure_ascii=False, indent=2))
    r = proof.result
    assert r["names"] == NAMES and r["folders"] == [1, 0, -1, 0, 0, 0, 0] and r["items"] == [0, 2, 1, 1, 1, 1, 0], r
    assert r["takes"] == 2 and r["active_take"] == "Warm triads" and r["midi_notes"] == 16 and not r["midi_muted"], r
    assert r["synths"] == 5 and r["alternate_notes"] == 12 and r["volume_points"] == 5 and r["pan_points"] == 3, r
    assert r["sends"] == 1 and r["send_destination"] == NAMES[6] and r["markers"] == 3 and r["regions"] == 2, r
    fx = r["effects"]
    for k, target in {"melody_lowcut_hz": 100, "bass_threshold_db": -15, "bass_makeup_db": 3, "master_threshold_db": -4.5, "master_ceiling_db": -1.0, "reverb_room_size": 90, "reverb_wet_db": -12}.items():
        assert abs(fx[k] - target) <= 0.11, fx
    assert fx["bass_auto_makeup"] == 0 and fx["enabled"] == 4 and r["tempo"] == 120 and r["external_sources"] == 0, r

def build(root: Path, render: bool = False, steps: bool = False) -> Path:
    root = Path(root).expanduser().resolve(); root.mkdir(parents=True, exist_ok=False)
    if steps: (root / "steps").mkdir()
    checkpoints: dict[int, list[str]] = {}
    cp = lambda lbl: checkpoints.setdefault(len(ops), []).append(lbl) if steps else None
    project = root / "seed.rpp"; project.write_text(read_text("examples/minimal.rpp"), encoding="utf-8")
    if steps:
        (root / "steps/000-blank.rpp").write_text(project.read_text(encoding="utf-8"), encoding="utf-8")
        (root / "steps/index.jsonl").write_text(json.dumps({"file": "000-blank.rpp", "label": "blank", "tracks": 0, "items": 0}) + "\n", encoding="utf-8")
    doc = parse(project); patch.set_marker(doc, 1, 0, "START / 120 BPM"); project.write_text(emit(doc), encoding="utf-8")
    ops = [{"op": "project.set_tempo", "args": [120]}]; cp("tempo-and-start-marker")
    colors = [(82, 155, 210)] * 3 + [(219, 162, 76), (111, 189, 145), (177, 138, 214), (188, 188, 188)]
    for i, name in enumerate(NAMES):
        ops += [{"op": "track.create", "args": [i, name]}, {"op": "track.set_color", "args": [i, *colors[i]]}, {"op": "track.set_volume_db", "args": [i, -6 if i != 6 else -18]}]
        cp(f"track-{i + 1}-{name.split()[1].lower()}")
    for i in range(1, 6):
        ops += [{"op": "midi.create_item", "args": [i, 0, 16]}, {"op": "fx.add_by_name", "args": [i, "VSTi: ReaSynth (Cockos)"]}]
        cp(f"midi-item-and-reasynth-track-{i + 1}")
    for b in range(32):
        ops.append({"op": "midi.insert_note", "args": [1, 0, 36, 90, b * 0.5, b * 0.5 + 0.1]})
        if (b + 1) % 8 == 0: cp(f"pulse-{b + 1}-notes")
    for t_i in range(64):
        ops.append({"op": "midi.insert_note", "args": [2, 0, 96, 45, t_i * 0.25, t_i * 0.25 + 0.04]})
        if (t_i + 1) % 16 == 0: cp(f"ticks-{t_i + 1}-notes")
    for blk, notes in enumerate([(48, 52, 55), (45, 48, 52), (41, 45, 48), (43, 47, 50)]):
        for n in notes: ops.append({"op": "midi.insert_note", "args": [4, 0, n, 65, blk * 4, blk * 4 + 3.8]})
        for b in range(8): ops.append({"op": "midi.insert_note", "args": [3, 0, notes[0] - 12, 80, blk * 4 + b * 0.5, blk * 4 + b * 0.5 + 0.4]})
        cp(f"chords-and-bass-section-{blk + 1}")
    for ed in [{"op": "item.split_at", "args": [1, 0, 8]}, {"op": "track.set_pan", "args": [2, 0.25]}, {"op": "routing.create_send", "args": [4, 6]}, {"op": "env.set_points_db", "args": [4, "Volume", [[0, -18, 0], [2, -6, 0], [8, -10, 0], [14, -6, 0], [16, -24, 0]]]}, {"op": "marker.add", "args": [2, 8, "B / alternate take available"]}, {"op": "marker.add", "args": [3, 16, "END"]}, {"op": "marker.add_region", "args": [10, 0, 8, "A / C - Am"]}, {"op": "marker.add_region", "args": [11, 8, 16, "B / F - G"]}]:
        ops.append(ed); cp(ed["op"].replace(".", "-") + "-" + str(len(ops)))
    for i in range(16):
        ops.append({"op": "midi.insert_note", "args": [5, 0, [60, 64, 67, 72][i % 4], 88, i, i + 0.4]})
        if (i + 1) % 4 == 0 and i < 15: cp(f"melody-{i + 1}-notes")
    script, session, t0 = generate({"modules": ["take", "env"], "ops": ops}, root / "build.lua"), root / "Show-Session.rpp", time.monotonic()
    compose(script, root, "build", checkpoints)
    proof = run(project, script, save_as=session, resource=root / "resource", run_root=root / "runs")
    (root / "build-proof.json").write_text(json.dumps(proof.to_dict(), indent=2), encoding="utf-8"); verify(proof)
    expect(parse(session)).track_count(7).track(4).name(NAMES[4]).item_count(1)
    if any(n.find_line("FILE") for n in parse(session).root.iter_chunks("SOURCE")): raise RuntimeError("Demo unexpectedly depends on an external media file")
    check = generate({"ops": []}, root / "inspect.lua"); compose(check, root, "inspect")
    reopened = run(session, check, resource=root / "resource", run_root=root / "runs")
    (root / "reopen-proof.json").write_text(json.dumps(reopened.to_dict(), indent=2), encoding="utf-8"); verify(reopened)
    if render:
        res = run_bounded(platform.build_command(resolve_executable(platform.find_reaper()), "-renderproject", str(session), "-nosplash", "-ignoreerrors", resource=root / "resource"), timeout=60)
        (root / "render.log").write_text(res.stdout + res.stderr, encoding="utf-8")
        if res.returncode: raise RuntimeError("Render failed; see render.log")
        expect_audio(root / "Show-Session.wav").duration(24, tol=0.1).not_silent().no_clipping()
    print(json.dumps({"project": str(session), "verified": True, "rendered": render, "seconds": round(time.monotonic() - t0, 2)}, indent=2))
    return session

if __name__ == "__main__":
    p = argparse.ArgumentParser(); p.add_argument("output", type=Path); p.add_argument("--render", action="store_true"); p.add_argument("--steps", action="store_true")
    a = p.parse_args(); build(a.output, a.render, a.steps)
