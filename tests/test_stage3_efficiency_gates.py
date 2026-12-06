from __future__ import annotations
import importlib.util, io, json, os, subprocess, sys
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
import pytest
from rac.__main__ import main as cli_main
from rac.luagen import check_api, suggest_api, validate
from rac.resources import read_text
from rac.rpp import parse, patch

ROOT = Path(__file__).resolve().parents[1]

def _gate(gate_id: str, ok: bool, reason: str, hint: str) -> None:
    if not ok:
        pytest.fail(f"[{gate_id}] Gate failed: {reason} | Hint: {hint}")

def _cli(*argv: str) -> tuple[int, dict | str]:
    buf, err = io.StringIO(), io.StringIO()
    with redirect_stdout(buf), redirect_stderr(err):
        rc = cli_main(list(argv))
    raw = buf.getvalue().strip()
    try:
        return rc, json.loads(raw)
    except Exception:
        return rc, raw

def test_s3_g01_static_reascript_api_preflight_validator(tmp_path: Path) -> None:
    bad_fn = check_api('local tr = reaper.GetTrack(0, 0)\nreaper.SetTrackVolume(tr, 0.5)\nreaper.AddMarker(0, 1.0, "A")\n')
    _gate(
        "S3-G01A",
        len(bad_fn) == 2 and bad_fn[0]["code"] == "unknown_api" and any("SetMediaTrackInfo_Value" in s["lua_signature"] for s in bad_fn[0]["suggestions"]) and any("AddProjectMarker" in s["lua_signature"] for s in bad_fn[1]["suggestions"]),
        f"Unknown ReaScript APIs or candidate suggestions missed: {bad_fn}",
        "Ensure check_api flags unknown reaper.* calls and ranks official api_index.json signatures.",
    )

    bad_arity = check_api('reaper.InsertTrackAtIndex(0)\nlocal tr = reaper.GetTrack(0, 0)\nreaper.GetSetMediaTrackInfo_String(tr, "P_NAME", "Lead")\n')
    _gate(
        "S3-G01B",
        len(bad_arity) == 2 and all(x["code"] == "bad_arity" for x in bad_arity),
        f"Wrong-arity ReaScript calls were not caught: {bad_arity}",
        "Verify required vs optional parameter arity from lua_signature in check_api.",
    )

    clean_valid = check_api(
        '-- reaper.TotallyFakeInComment()\n'
        '--[[\n reaper.FakeInBlockComment()\n]]\n'
        'local s = "reaper.FakeInString(1, 2, 3)"\n'
        'local m = [[reaper.FakeInLongString()]]\n'
        'local tr = reaper.GetTrack(0, 0)\n'
        'local _, n1 = reaper.TrackFX_GetFXName(tr, 0)\n'
        'local _, n2 = reaper.TrackFX_GetFXName(tr, 0, "")\n'
        'reaper.GetSetMediaTrackInfo_String(tr, "P_NAME", "A, B, C", true)\n',
        allow_defer=False,
    )
    _gate(
        "S3-G01C",
        clean_valid == [],
        f"Valid Lua/ReaScript idioms or commented/quoted fake APIs triggered false positives: {clean_valid}",
        "Strip Lua comments and string contents while preserving quote placeholders and string-return buffer compatibility.",
    )

    defer_headless = check_api("reaper.defer(function() end)\n", allow_defer=False)
    defer_gui = check_api("reaper.defer(function() end)\n", allow_defer=True)
    _gate(
        "S3-G01D",
        len(defer_headless) == 1 and defer_headless[0]["code"] == "defer_forbidden" and defer_gui == [],
        f"Headless defer policy mismatch: headless={defer_headless}, gui={defer_gui}",
        "Block reaper.defer/runloop when allow_defer=False while permitting standalone GUI checks when allow_defer=True.",
    )

    lua_file = tmp_path / "bad.lua"
    lua_file.write_text("reaper.InsertTrackAtIndex(0)\n", encoding="utf-8")
    with pytest.raises(ValueError, match="API_PREFLIGHT"):
        validate(lua_file)
    rc_bad, payload_bad = _cli("check", str(lua_file), "--headless")
    lua_ok = tmp_path / "ok.lua"
    lua_ok.write_text("reaper.InsertTrackAtIndex(0, true)\n", encoding="utf-8")
    rc_ok, payload_ok = _cli("check", str(lua_ok), "--headless")
    _gate(
        "S3-G01E",
        rc_bad == 2 and isinstance(payload_bad, dict) and not payload_bad["ok"] and rc_ok == 0 and isinstance(payload_ok, dict) and payload_ok["ok"],
        f"reacli check CLI contract failed: bad=({rc_bad},{payload_bad}) ok=({rc_ok},{payload_ok})",
        "Expose static syntax + API preflight via 'reacli check <script.lua> [--headless]'.",
    )

def test_s3_g02_one_shot_rpp_inspect_and_batch_knowledge(tmp_path: Path) -> None:
    doc = parse(read_text("examples/minimal.rpp"))
    patch.set_value(doc, patch.ensure_line(doc, doc.root, "TEMPO", ["132", "4", "4"]), 0, "132", section="project")
    patch.set_marker(doc, 1, 2.5, "Drop")
    rpp_path = tmp_path / "inspect_me.rpp"
    doc.save(rpp_path, overwrite=True)

    rc, info = _cli("rpp", "inspect", str(rpp_path))
    _gate(
        "S3-G02",
        rc == 0 and isinstance(info, dict) and info["ok"] and info["tempo"] == [132.0, 4, 4] and len(info["markers"]) == 1 and info["markers"][0]["name"] == "Drop",
        f"reacli rpp inspect returned unexpected output: rc={rc} info={info}",
        "Ensure 'reacli rpp inspect' emits tempo, markers, render config, and per-track summaries in one JSON payload.",
    )

    rc_batch, batch = _cli("knowledge", "api", "CountTracks", "InsertTrackAtIndex", "--compact")
    rc_miss, miss = _cli("knowledge", "api", "SetTrackVolume")
    rc_rpp, rpp_hit = _cli("knowledge", "rpp", "TEMPO")
    rc_srch, srch = _cli("knowledge", "search", "envelope")
    _gate(
        "S3-G03",
        rc_batch == 0
        and isinstance(batch, dict)
        and "CountTracks" in batch["entries"]
        and "InsertTrackAtIndex" in batch["entries"]
        and rc_miss == 2
        and isinstance(miss, dict)
        and len(miss.get("suggestions", [])) >= 1
        and rc_rpp == 0
        and isinstance(rpp_hit, dict)
        and rpp_hit["ok"]
        and rc_srch == 0
        and isinstance(srch, dict)
        and len(srch["api"]) >= 1,
        f"Batch/fuzzy knowledge lookup failed: batch={batch}, miss={miss}, rpp={rpp_hit}, search={srch}",
        "Support multi-API --compact lookup, suggestions on unknown APIs, cross-section RPP lookup, and knowledge search.",
    )

def test_s3_g04_toolkit_compose_and_live_one_step_run(tmp_path: Path) -> None:
    tk_path = ROOT / "integrations/agents/reaper-agent-cli/scripts/toolkit.py"
    spec = importlib.util.spec_from_file_location("tk_s3", tk_path)
    tk = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tk)

    defer_body = tmp_path / "defer.body.lua"
    defer_body.write_text("local function body()\n  reaper.defer(function() end)\nend\n", encoding="utf-8")
    with pytest.raises(ValueError, match="defer"):
        tk.compose(defer_body, tmp_path / "defer_out.lua")

    good_body = tmp_path / "good.body.lua"
    good_body.write_text("local function body()\n  RUN.result = { n = reaper.CountTracks(0) }\nend\n", encoding="utf-8")
    out_lua = tmp_path / "composed.lua"
    tk.compose(good_body, out_lua)
    with pytest.raises(FileExistsError):
        tk.compose(good_body, out_lua)
    tk.compose(good_body, out_lua, overwrite=True)
    _gate("S3-G04A", out_lua.is_file(), "toolkit.compose --force failed to overwrite", "Allow overwrite=True when --force is passed to toolkit.py compose.")

    if os.environ.get("RAC_TEST_LIVE") == "1":
        seed = tmp_path / "seed.rpp"
        seed.write_text(read_text("examples/minimal.rpp"), encoding="utf-8")
        saved = tmp_path / "out/edited.rpp"
        wav = tmp_path / "out/rendered.wav"
        code = (
            'reaper.SetCurrentBPM(0, 125, true)\n'
            'reaper.InsertTrackAtIndex(0, true)\n'
            'local tr = reaper.GetTrack(0, 0)\n'
            'reaper.GetSetMediaTrackInfo_String(tr, "P_NAME", "Synth", true)\n'
            'local fx = reaper.TrackFX_AddByName(tr, "VSTi: ReaSynth (Cockos)", false, -1)\n'
            'assert(fx >= 0, "ReaSynth missing")\n'
            'local it = reaper.CreateNewMIDIItemInProj(tr, 0, 0.5, false)\n'
            'local tk = reaper.GetActiveTake(it)\n'
            'reaper.MIDI_InsertNote(tk, false, false, reaper.MIDI_GetPPQPosFromProjTime(tk, 0), reaper.MIDI_GetPPQPosFromProjTime(tk, 0.4), 0, 69, 100, true)\n'
            'reaper.MIDI_Sort(tk)\n'
            'RUN.result = { tracks = reaper.CountTracks(0), bpm = reaper.Master_GetTempo() }'
        )
        rc, res = _cli("run", "--project", str(seed), "--code", code, "--save-as", str(saved), "--render", str(wav), "--srate", "22050", "--channels", "1")
        _gate(
            "S3-G04B",
            rc == 0 and isinstance(res, dict) and res["ok"] and saved.is_file() and wav.is_file() and res["result"]["tracks"] == 1 and res["rendered"]["sample_rate"] == 22050,
            f"One-step reacli run + save + render failed: rc={rc} res={res}",
            "Ensure 'reacli run' composes inline code, validates APIs, saves project, and renders WAV in one invocation.",
        )

def test_s3_g05_skill_compact_self_contained_contract() -> None:
    skill_txt = (ROOT / "integrations/agents/reaper-agent-cli/SKILL.md").read_text(encoding="utf-8")
    lines = skill_txt.splitlines()
    required_tokens = [
        "rac rpp inspect",
        "rac knowledge api",
        "--compact",
        "TOOL check",
        "TOOL run",
        "MIDI_GetPPQPosFromProjTime",
        "ScaleToEnvelopeMode",
        "SetMediaTrackInfo_Value",
        "AddProjectMarker",
        "reaper.defer",
    ]
    missing = [t for t in required_tokens if t not in skill_txt]
    _gate(
        "S3-G05",
        len(lines) <= 120 and len(skill_txt.encode("utf-8")) <= 9950 and not missing and "Do **NOT** run `doctor`" in skill_txt,
        f"SKILL.md violated compact/self-contained contract: lines={len(lines)}, bytes={len(skill_txt.encode('utf-8'))}, missing={missing}",
        "Keep SKILL.md <=120 lines with self-contained fast paths, canonical ReaScript signatures, and no upfront doctor ceremony.",
    )

def test_s3_g07_subcommand_help_and_json_flag_tolerance(tmp_path: Path) -> None:
    for sub in (["knowledge", "--help"], ["knowledge", "help"], ["rpp", "--help"], ["verify", "help"], ["verify", "audio", "--help"], ["pool", "--help"], ["media", "--help"]):
        rc, out = _cli(*sub)
        _gate("S3-G07A", rc == 0 and "unknown" not in str(out).lower(), f"Subcommand {sub} failed --help: rc={rc} out={out}", "Handle -h/--help/help cleanly across all CLI subcommands.")
    rc_j, out_j = _cli("knowledge", "api", "CountTracks", "--json")
    _gate("S3-G07B", rc_j == 0 and isinstance(out_j, dict) and out_j["ok"], f"knowledge api --json failed: rc={rc_j} out={out_j}", "Accept optional --json flag in 'reacli knowledge'.")
    if os.environ.get("RAC_TEST_LIVE") == "1":
        seed = tmp_path / "render_cli.rpp"; seed.write_text(read_text("examples/minimal.rpp"), encoding="utf-8")
        out_wav = tmp_path / "render_cli.wav"
        rc_r, res_r = _cli("render", str(seed), str(out_wav), "--srate", "22050", "--channels", "1", "--start", "0", "--end", "0.25")
        _gate("S3-G07C", rc_r == 0 and isinstance(res_r, dict) and res_r["ok"] and out_wav.is_file(), f"reacli render CLI failed: rc={rc_r} res={res_r}", "Expose 'reacli render PROJECT.rpp OUT.wav' and 'reacli media render' on CLI.")

def test_s3_g06_dev_trajectory_reflection_gates(tmp_path: Path) -> None:
    from rac.luagen import generate

    nested_lua = generate({"ops": [{"op": "project.set_tempo", "args": [128]}]}, tmp_path / "deep/nested/create.lua")
    _gate("S3-G06A", nested_lua.is_file(), "generate() failed when parent directory did not exist", "Call target.parent.mkdir(parents=True, exist_ok=True) in luagen.generate.")

    rpp_src = (
        '<REAPER_PROJECT 0.1 "7.77" 0\n'
        '  TEMPO 145 4 4\n'
        '  <TRACK {11111111-1111-4111-8111-111111111111}\n'
        '    NAME Lead\n'
        '    MUTESOLO 1 2 0\n'
        '    <ITEM\n'
        '      POSITION 1.0\n'
        '      LENGTH 2.0\n'
        '      MUTE 1 1\n'
        '    >\n'
        '  >\n'
        '>\n'
    )
    f_rpp = tmp_path / "mute_case.rpp"
    f_rpp.write_text(rpp_src, encoding="utf-8")
    rc1, g_proj = _cli("rpp", "get", str(f_rpp), "project:TEMPO")
    rc2, g_item = _cli("rpp", "get", str(f_rpp), "track:0:item:0:MUTE")
    rc3, insp = _cli("rpp", "inspect", str(f_rpp))
    _gate(
        "S3-G06B",
        rc1 == 0 and g_proj["values"] == ["145", "4", "4"] and rc2 == 0 and g_item["values"] == ["1", "1"] and rc3 == 0 and insp["tracks"][0]["items"][0]["mute_values"] == ["1", "1"],
        f"Nested rpp get or multi-token mute_values failed: proj={g_proj}, item={g_item}, insp={insp}",
        "Support project:KEY and track:N:item:M:KEY in rpp get, and expose mute_values/mutesolo in rpp inspect.",
    )

    if os.environ.get("RAC_TEST_LIVE") == "1":
        composed_rpp = tmp_path / "from_scratch/project.rpp"
        rc_run, out_run = _cli("run", "--ops", '[{"op":"track.create","args":[0,"PanLeft"]},{"op":"track.set_pan","args":[0,-0.5]}]', "--save-as", str(composed_rpp))
        helper_lua = tmp_path / "helper.lua"
        helper_lua.write_text('function set_pan_helper(idx, p)\n  local tr = reaper.GetTrack(0, idx)\n  reaper.SetMediaTrackInfo_Value(tr, "D_PAN", p)\n  return reaper.GetMediaTrackInfo_Value(tr, "D_PAN")\nend\n', encoding="utf-8")
        rc_inc, out_inc = _cli("run", "--include", str(helper_lua), "--code", "reaper.InsertTrackAtIndex(0, true); RUN.result = { pan = set_pan_helper(0, 0.25) }")
        _gate(
            "S3-G06C",
            rc_run == 0 and out_run["ok"] and composed_rpp.is_file() and parse(composed_rpp).project.tracks[0].pan == pytest.approx(-0.5) and rc_inc == 0 and out_inc["ok"] and out_inc["result"]["pan"] == pytest.approx(0.25),
            f"Project-less or --include 'reacli run' failed: ops=({rc_run},{out_run}) inc=({rc_inc},{out_inc})",
            "Allow omitting --project and loading helper Lua files via --include in 'reacli run'.",
        )


def test_s3_g08_fastpath_020_example_and_migration_docs(tmp_path: Path) -> None:
    mig_en = ROOT / "docs/migration-0.2.0.md"
    mig_zh = ROOT / "docs/migration-0.2.0.zh-CN.md"
    readme_en = (ROOT / "README.md").read_text(encoding="utf-8")
    readme_zh = (ROOT / "README.zh-CN.md").read_text(encoding="utf-8")
    req_mig = ("check_reaper_api", "rpp inspect", "reacli run", "reacli check", "reacli render", ".reacli-toolkit")
    _gate(
        "S3-G08A",
        mig_en.is_file()
        and mig_zh.is_file()
        and all(k in mig_en.read_text(encoding="utf-8") for k in req_mig)
        and all(k in mig_zh.read_text(encoding="utf-8") for k in req_mig)
        and "docs/migration-0.2.0.md" in readme_en
        and "docs/migration-0.2.0.zh-CN.md" in readme_zh
        and "examples/fastpath_020.py" in readme_en
        and "examples/fastpath_020.py" in readme_zh,
        "0.1.0->0.2.0 migration guides or README fast-path links are missing or incomplete",
        "Keep bilingual docs/migration-0.2.0*.md and README fast-path/skill examples synced.",
    )

    skill_txt = (ROOT / "integrations/agents/reaper-agent-cli/SKILL.md").read_text(encoding="utf-8")
    py_block = skill_txt.split("```python\n", 1)[1].split("```", 1)[0]
    skill_ws = tmp_path / "skill_snippet_ws"
    skill_ws.mkdir()
    seed_doc = parse(read_text("examples/minimal.rpp"))
    tr_el = patch.ensure_line
    seed_rpp = (
        '<REAPER_PROJECT 0.1 "7.77" 0\n'
        '  <TRACK {11111111-1111-4111-8111-111111111111}\n'
        '    NAME Track0\n'
        '    <ITEM\n'
        '      POSITION 0.0\n'
        '      LENGTH 1.0\n'
        '    >\n'
        '  >\n'
        '>\n'
    )
    (skill_ws / "input.rpp").write_text(seed_rpp, encoding="utf-8")
    del seed_doc, tr_el
    proc_snip = subprocess.run([sys.executable, "-c", py_block], cwd=skill_ws, capture_output=True, text=True)
    _gate(
        "S3-G08B",
        proc_snip.returncode == 0 and (skill_ws / "output/project.rpp").is_file(),
        f"SKILL.md embedded Python RPP snippet failed: rc={proc_snip.returncode} stderr={proc_snip.stderr}",
        "Ensure the Python RPP editing snippet in SKILL.md matches current rac.rpp.patch signatures.",
    )

    fp_script = ROOT / "examples/fastpath_020.py"
    off_dir = tmp_path / "fp_offline"
    proc_off = subprocess.run([sys.executable, str(fp_script), str(off_dir), "--offline-only"], capture_output=True, text=True)
    off_json = json.loads(proc_off.stdout) if proc_off.returncode == 0 and proc_off.stdout.strip() else {}
    _gate(
        "S3-G08C",
        proc_off.returncode == 0 and off_json.get("ok") is True and off_json["caught_hallucination"]["name"] == "SetTrackVolume",
        f"examples/fastpath_020.py --offline-only failed: rc={proc_off.returncode} stderr={proc_off.stderr} out={proc_off.stdout}",
        "Ensure examples/fastpath_020.py runs cleanly offline and reports caught_hallucination + rpp inspect.",
    )

    if os.environ.get("RAC_TEST_LIVE") == "1":
        live_dir = tmp_path / "fp_live"
        proc_live = subprocess.run([sys.executable, str(fp_script), str(live_dir)], capture_output=True, text=True)
        live_json = json.loads(proc_live.stdout) if proc_live.returncode == 0 and proc_live.stdout.strip() else {}
        _gate(
            "S3-G08D",
            proc_live.returncode == 0 and live_json.get("ok") is True and live_json.get("live_run", {}).get("audio_verified") is True,
            f"examples/fastpath_020.py live mode failed: rc={proc_live.returncode} stderr={proc_live.stderr} out={proc_live.stdout}",
            "Ensure examples/fastpath_020.py completes one-step run + render + verify audio when RAC_TEST_LIVE=1.",
        )


def test_s3_g09_release_020_version_alignment() -> None:
    import rac
    import reaper_parser

    compat = json.loads((ROOT / "integrations/agents/reaper-agent-cli/compatibility.json").read_text(encoding="utf-8"))
    pub = json.loads((ROOT / "docs/ecosystem/publication.json").read_text(encoding="utf-8"))
    changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    _gate(
        "S3-G09",
        rac.__version__ == "0.2.0"
        and reaper_parser.__version__ == "0.2.0"
        and compat.get("reacli") == "0.2.0"
        and compat.get("reaper-parser") == "0.2.0"
        and compat.get("bundle_version") == "0.2.0"
        and pub.get("published", {}).get("reacli") == "0.2.0"
        and pub.get("published", {}).get("reaper-parser") == "0.2.0"
        and "## 0.2.0" in changelog,
        f"0.2.0 version alignment mismatch: rac={rac.__version__}, parser={reaper_parser.__version__}, compat={compat}, pub={pub}",
        "Keep rac, reaper-parser, compatibility.json, publication.json, and CHANGELOG.md aligned at 0.2.0.",
    )
