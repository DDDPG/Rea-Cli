from __future__ import annotations

import argparse
import io
import json
from contextlib import redirect_stdout
from pathlib import Path

from rac.__main__ import main as cli_main
from rac.luagen import check_api
from rac.resources import read_text
from rac.rpp import parse, patch


def run_cli(*argv: str) -> tuple[int, dict]:
    buf = io.StringIO()
    with redirect_stdout(buf):
        code = cli_main(list(argv))
    return code, json.loads(buf.getvalue())


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("output_directory")
    parser.add_argument("--offline-only", action="store_true")
    args = parser.parse_args(argv)
    out_dir = Path(args.output_directory).expanduser()
    if out_dir.exists() or out_dir.is_symlink():
        raise FileExistsError(f"Output directory must not already exist: {out_dir}")
    out_dir.mkdir(parents=True)

    hallucination_check = check_api(
        'local tr = reaper.GetTrack(0, 0)\nreaper.SetTrackVolume(tr, 0.5)\n',
        allow_defer=False,
    )
    _, compact_apis = run_cli("knowledge", "api", "InsertTrackAtIndex", "SetMediaTrackInfo_Value", "--compact")

    offline_rpp = out_dir / "offline_seeded.rpp"
    doc = parse(read_text("examples/minimal.rpp"))
    patch.set_value(doc, patch.ensure_line(doc, doc.root, "TEMPO", ["120", "4", "4"]), 0, "128", section="project")
    patch.set_marker(doc, 1, 2.0, "Intro")
    doc.save(offline_rpp, overwrite=True)
    _, offline_summary = run_cli("rpp", "inspect", str(offline_rpp))

    report: dict = {
        "ok": bool(hallucination_check and compact_apis.get("ok") and offline_summary.get("ok")),
        "mode": "offline" if args.offline_only else "live",
        "caught_hallucination": {
            "name": hallucination_check[0]["fn"],
            "suggested": [s["name"] for s in hallucination_check[0]["suggestions"][:3]],
        },
        "compact_api_signatures": compact_apis["entries"],
        "offline_inspect": {"tempo": offline_summary["tempo"], "markers": offline_summary["markers"]},
    }

    if not args.offline_only:
        saved_rpp = out_dir / "live_session.rpp"
        rendered_wav = out_dir / "preview.wav"
        lua_code = (
            'reaper.SetCurrentBPM(0, 128, true)\n'
            'reaper.InsertTrackAtIndex(0, true)\n'
            'local tr = reaper.GetTrack(0, 0)\n'
            'reaper.GetSetMediaTrackInfo_String(tr, "P_NAME", "FastSynth", true)\n'
            'reaper.SetMediaTrackInfo_Value(tr, "D_PAN", -0.25)\n'
            'local fx = reaper.TrackFX_AddByName(tr, "VSTi: ReaSynth (Cockos)", false, -1)\n'
            'assert(fx >= 0, "ReaSynth missing")\n'
            'local it = reaper.CreateNewMIDIItemInProj(tr, 0.0, 0.6, false)\n'
            'local tk = reaper.GetActiveTake(it)\n'
            'local p0 = reaper.MIDI_GetPPQPosFromProjTime(tk, 0.0)\n'
            'local p1 = reaper.MIDI_GetPPQPosFromProjTime(tk, 0.5)\n'
            'reaper.MIDI_InsertNote(tk, false, false, p0, p1, 0, 69, 100, true)\n'
            'reaper.MIDI_Sort(tk)\n'
            'RUN.result = { tracks = reaper.CountTracks(0), tempo = reaper.Master_GetTempo() }'
        )
        rc_run, run_res = run_cli(
            "run",
            "--project", str(offline_rpp),
            "--code", lua_code,
            "--save-as", str(saved_rpp),
            "--render", str(rendered_wav),
            "--srate", "22050",
            "--channels", "1",
        )
        rc_insp, live_summary = run_cli("rpp", "inspect", str(saved_rpp)) if rc_run == 0 else (2, {})
        rc_aud, audio_summary = (
            run_cli("verify", "audio", str(rendered_wav), "duration=0.6", "tol=0.25", "not_silent", "no_clipping")
            if rc_run == 0
            else (2, {})
        )
        report["ok"] = bool(report["ok"] and rc_run == 0 and rc_insp == 0 and rc_aud == 0)
        report["live_run"] = {
            "result": run_res.get("result"),
            "saved_rpp": str(saved_rpp),
            "rendered_wav": str(rendered_wav),
            "track_summary": live_summary.get("tracks", []),
            "audio_verified": audio_summary.get("ok", False),
        }

    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0 if report["ok"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
