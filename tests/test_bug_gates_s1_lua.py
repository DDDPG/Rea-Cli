from __future__ import annotations

import json
import math
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from rac.knowledge.extract_api import clean, extract_api_html, parse_lua_sig
from rac.knowledge.extract_reaperdoc import TSLiteralParser, build_annotated_md, extract_const
from rac.luagen import generate, validate
from rac.luagen.generator import BODY_PAT, _lua_literal
from rac.resources import asset, read_text


def _gate(bug_id: str, condition: bool, reason: str, hint: str) -> None:
    if not condition:
        pytest.fail(f"[{bug_id}] Gate failed: {reason} | Hint: {hint}")


def _lua_bin() -> str:
    found = shutil.which("lua5.4") or shutil.which("lua")
    if not found:
        pytest.skip("Lua runtime not installed")
    return found


MOCK_REAPER = """
local tracks = {}
local markers = {}
local ext_state = {}
local proj_info = {}
local proj_str = {}
local proj_notes = ""
local proj_path = "/tmp/mock.rpp"
local bpm = 120.0
local cursor = 0.0
local loop_s, loop_e = 0.0, 0.0
local master_track = { is_master = true, selected = false, items = {}, fx = {}, envs = {}, sends = {}, name = "MASTER", vol = 1.0, pan = 0.0, color = 0, mute = 0, solo = 0 }

local function make_track(name)
  return {
    name = name or "",
    vol = 1.0,
    pan = 0.0,
    mute = 0,
    solo = 0,
    color = 0,
    selected = false,
    guid = "{11111111-2222-3333-4444-555555555555}",
    items = {},
    fx = {},
    envs = {},
    sends = {},
  }
end

reaper = {
  time_precise = function() return 1.25 end,
  CountTracks = function() return #tracks end,
  GetTrack = function(_, idx) return tracks[idx + 1] end,
  GetMasterTrack = function() return master_track end,
  GetTrackName = function(tr)
    if tr.name == "" then
      for i, t in ipairs(tracks) do
        if t == tr then return true, "Track " .. i end
      end
    end
    return true, tr.name
  end,
  GetSetMediaTrackInfo_String = function(tr, key, val, is_set)
    if key == "P_NAME" then
      if is_set then tr.name = val end
      return true, tr.name
    end
    return false, ""
  end,
  InsertTrackAtIndex = function(idx)
    table.insert(tracks, idx + 1, make_track(""))
  end,
  DeleteTrack = function(tr)
    for i, t in ipairs(tracks) do
      if t == tr then table.remove(tracks, i); return end
    end
  end,
  GetMediaTrackInfo_Value = function(tr, key)
    if key == "D_VOL" then return tr.vol end
    if key == "D_PAN" then return tr.pan end
    if key == "B_MUTE" then return tr.mute end
    if key == "I_SOLO" then return tr.solo end
    if key == "I_CUSTOMCOLOR" then return tr.color end
    if key == "IP_TRACKNUMBER" then
      for i, t in ipairs(tracks) do if t == tr then return i end end
      return 0
    end
    return 0
  end,
  SetMediaTrackInfo_Value = function(tr, key, val)
    if key == "D_VOL" then tr.vol = val
    elseif key == "D_PAN" then tr.pan = val
    elseif key == "B_MUTE" then tr.mute = val
    elseif key == "I_SOLO" then tr.solo = val
    elseif key == "I_CUSTOMCOLOR" then tr.color = val end
    return true
  end,
  ColorToNative = function(r, g, b) return (r * 65536) + (g * 256) + b end,
  GetTrackGUID = function(tr) return tr.guid end,
  CountSelectedTracks2 = function(_, want_master)
    local c = (want_master and master_track.selected) and 1 or 0
    for _, t in ipairs(tracks) do if t.selected then c = c + 1 end end
    return c
  end,
  GetSelectedTrack2 = function(_, idx, want_master)
    local list = {}
    if want_master and master_track.selected then list[#list + 1] = master_track end
    for _, t in ipairs(tracks) do if t.selected then list[#list + 1] = t end end
    return list[idx + 1]
  end,
  SetOnlyTrackSelected = function(tr)
    master_track.selected = (tr == master_track)
    for _, t in ipairs(tracks) do t.selected = (t == tr) end
  end,
  SetTrackSelected = function(tr, sel)
    tr.selected = sel and true or false
  end,
  Main_OnCommand = function(cmd)
    if cmd == 40297 then
      for _, t in ipairs(tracks) do t.selected = false end
    elseif cmd == 40406 or cmd == 40407 or cmd == 40867 then
      local map = { [40406] = "Volume", [40407] = "Pan", [40867] = "Mute" }
      local ename = map[cmd]
      for _, t in ipairs(tracks) do
        if t.selected then
          t.envs[ename] = t.envs[ename] or { name = ename, scaling = ename == "Volume" and 1 or 0, pts = {} }
          t.env_order = t.env_order or {}
          local found = false
          for _, ex in ipairs(t.env_order) do if ex == t.envs[ename] then found = true end end
          if not found then t.env_order[#t.env_order + 1] = t.envs[ename] end
        end
      end
    end
  end,
  GetTrackEnvelopeByName = function(tr, name) return tr.envs[name] end,
  CountTrackEnvelopes = function(tr) return tr.env_order and #tr.env_order or 0 end,
  GetTrackEnvelope = function(tr, idx) return tr.env_order and tr.env_order[idx + 1] or nil end,
  GetEnvelopeName = function(env) return true, env.name end,
  GetEnvelopeScalingMode = function(env) return env.scaling end,
  ScaleToEnvelopeMode = function(mode, val) return mode == 1 and (val * 2.0) or val end,
  ScaleFromEnvelopeMode = function(mode, val) return mode == 1 and (val / 2.0) or val end,
  DeleteEnvelopePointRange = function(env, t1, t2)
    local kept = {}
    for _, p in ipairs(env.pts) do
      if p.t < t1 or p.t >= t2 then kept[#kept + 1] = p end
    end
    env.pts = kept
  end,
  DeleteEnvelopePointEx = function(env, _, idx)
    table.remove(env.pts, idx + 1)
  end,
  InsertEnvelopePoint = function(env, t, v, s)
    env.pts[#env.pts + 1] = { t = t, v = v, s = s or 0 }
    return true
  end,
  Envelope_SortPoints = function(env)
    table.sort(env.pts, function(a, b) return a.t < b.t end)
  end,
  CountEnvelopePoints = function(env) return #env.pts end,
  GetEnvelopePoint = function(env, idx)
    local p = env.pts[idx + 1]
    return true, p.t, p.v, p.s, 0.0, false
  end,
  Envelope_Evaluate = function(env, time)
    if #env.pts == 0 then return 0, 0.0 end
    return 0, env.pts[1].v
  end,
  TrackFX_GetCount = function(tr) return #tr.fx end,
  TrackFX_AddByName = function(tr, name, _, instantiate)
    for i, f in ipairs(tr.fx) do
      if f.name == name or f.query == name then return i - 1 end
    end
    if instantiate == 0 then return -1 end
    if name == "MissingFX" then return -1 end
    tr.fx[#tr.fx + 1] = { name = "Resolved:" .. name, query = name, enabled = true, offline = false, params = { 0.5, 0.25 } }
    return #tr.fx - 1
  end,
  TrackFX_GetByName = function(tr, name)
    for i, f in ipairs(tr.fx) do
      if f.name == name then return i - 1 end
    end
    return -1
  end,
  TrackFX_GetFXName = function(tr, idx) return true, tr.fx[idx + 1].name end,
  TrackFX_GetEnabled = function(tr, idx) return tr.fx[idx + 1].enabled end,
  TrackFX_SetEnabled = function(tr, idx, en) tr.fx[idx + 1].enabled = en end,
  TrackFX_GetOffline = function(tr, idx) return tr.fx[idx + 1].offline end,
  TrackFX_GetNumParams = function(tr, idx) return #tr.fx[idx + 1].params end,
  TrackFX_GetParamName = function(_, _, p) return true, "P" .. p end,
  TrackFX_GetParam = function(tr, idx, p) return tr.fx[idx + 1].params[p + 1], 0.0, 1.0 end,
  TrackFX_GetParamNormalized = function(tr, idx, p) return tr.fx[idx + 1].params[p + 1] end,
  TrackFX_SetParamNormalized = function(tr, idx, p, v)
    if tr.fx[idx + 1].reject_set then return false end
    tr.fx[idx + 1].params[p + 1] = v
    return true
  end,
  CountTrackMediaItems = function(tr) return #tr.items end,
  GetTrackMediaItem = function(tr, idx) return tr.items[idx + 1] end,
  GetMediaItemInfo_Value = function(it, k)
    local m = { D_POSITION = it.pos, D_LENGTH = it.len, B_MUTE = it.mute or 0, D_FADEINLEN = it.fi or 0, D_FADEOUTLEN = it.fo or 0 }
    return m[k] or 0
  end,
  SetMediaItemInfo_Value = function(it, k, v)
    if k == "D_POSITION" then it.pos = v
    elseif k == "D_LENGTH" then it.len = v
    elseif k == "B_MUTE" then it.mute = v
    elseif k == "D_FADEINLEN" then it.fi = v
    elseif k == "D_FADEOUTLEN" then it.fo = v end
    return true
  end,
  SplitMediaItem = function(it, t)
    if it.fail_split then return nil end
    local right = { pos = t, len = (it.pos + it.len) - t, mute = 0, fi = 0, fo = 0, take = it.take }
    it.len = t - it.pos
    for _, tr in ipairs(tracks) do
      for idx, cand in ipairs(tr.items) do
        if cand == it then
          table.insert(tr.items, #tr.items + 1, right)
          table.sort(tr.items, function(a, b) return a.pos < b.pos end)
          return right
        end
      end
    end
    return right
  end,
  DeleteTrackMediaItem = function(tr, it)
    for i, c in ipairs(tr.items) do if c == it then table.remove(tr.items, i); return true end end
    return false
  end,
  GetActiveTake = function(it) return it.take end,
  TakeIsMIDI = function(tk)
    assert(tk ~= nil, "TakeIsMIDI called with nil")
    return tk.is_midi == true
  end,
  GetMediaItemTake_Source = function(tk) return tk.src end,
  GetMediaSourceFileName = function(src)
    assert(src ~= nil, "GetMediaSourceFileName called with nil")
    return src.file or ""
  end,
  GetMediaSourceType = function(src) return src.stype or "WAVE" end,
  GetMediaSourceLength = function(src) return src.len or 2.0, src.is_qn == true end,
  GetMediaSourceSampleRate = function(src) return src.sr or 44100 end,
  GetMediaSourceNumChannels = function(src) return src.ch or 2 end,
  GetMediaItemTakeInfo_Value = function(tk, k)
    if k == "D_PLAYRATE" then return tk.rate or 1.0 end
    if k == "D_STARTOFFS" then return tk.offs or 0.0 end
    return 0.0
  end,
  SetMediaItemTakeInfo_Value = function(tk, k, v)
    if k == "D_PLAYRATE" then tk.rate = v elseif k == "D_STARTOFFS" then tk.offs = v end
    return true
  end,
  GetSetMediaItemTakeInfo_String = function(tk, k, v, is_set)
    if k == "P_NAME" then if is_set then tk.name = v end; return true, tk.name or "" end
    return false, ""
  end,
  PCM_Source_CreateFromFile = function(path)
    if path:find("missing") then return nil end
    return { file = path, len = 2.0, is_qn = false }
  end,
  PCM_Source_Destroy = function() end,
  GetCursorPosition = function() return cursor end,
  SetEditCurPos = function(p) cursor = p end,
  InsertMedia = function(path)
    if path:find("missing") then return 0 end
    for _, t in ipairs(tracks) do
      if t.selected then
        t.items[#t.items + 1] = { pos = cursor, len = 2.0, take = { is_midi = false, name = "wav", src = { file = path, len = 2.0 } } }
        table.sort(t.items, function(a, b) return a.pos < b.pos end)
        return 1
      end
    end
    return 0
  end,
  CreateNewMIDIItemInProj = function(tr, s, e)
    local it = { pos = s, len = e - s, take = { is_midi = true, name = "midi", notes = {}, ccs = {}, src = { file = "", len = 4.0, is_qn = true, stype = "MIDI", sr = 0, ch = 0 } } }
    tr.items[#tr.items + 1] = it
    table.sort(tr.items, function(a, b) return a.pos < b.pos end)
    return it
  end,
  MIDI_GetPPQPosFromProjTime = function(_, sec) return sec * 960.0 end,
  MIDI_CountEvts = function(tk) return true, #tk.notes, #tk.ccs, 0 end,
  MIDI_GetNote = function(tk, idx)
    local n = tk.notes[idx + 1]
    return true, false, false, n.sp, n.ep, 0, n.pitch, n.vel
  end,
  MIDI_SetNote = function(tk, idx, _, _, sp, ep, _, pitch, vel)
    tk.notes[idx + 1] = { sp = sp, ep = ep, pitch = pitch, vel = vel }
    return true
  end,
  MIDI_InsertNote = function(tk, _, _, sp, ep, _, pitch, vel)
    tk.notes[#tk.notes + 1] = { sp = sp, ep = ep, pitch = pitch, vel = vel }
    return true
  end,
  MIDI_GetCC = function(tk, idx)
    local c = tk.ccs[idx + 1]
    return true, false, false, c.ppq, 0xB0, 0, c.cc, c.val
  end,
  MIDI_SetCC = function(tk, idx, _, _, ppq, _, _, cc, val)
    tk.ccs[idx + 1] = { ppq = ppq, cc = cc, val = val }
    return true
  end,
  MIDI_InsertCC = function(tk, _, _, ppq, _, _, cc, val)
    tk.ccs[#tk.ccs + 1] = { ppq = ppq, cc = cc, val = val }
    return true
  end,
  MIDI_Sort = function() end,
  CountProjectMarkers = function()
    local m, r = 0, 0
    for _, x in ipairs(markers) do if x.isrgn then r = r + 1 else m = m + 1 end end
    return #markers, m, r
  end,
  EnumProjectMarkers = function(i)
    local x = markers[i + 1]
    return i + 1, x.isrgn, x.pos, x.rgnend, x.name, x.idx
  end,
  AddProjectMarker = function(_, isrgn, pos, rgnend, name, want_idx)
    local assigned = want_idx > 0 and want_idx or (#markers + 1)
    markers[#markers + 1] = { isrgn = isrgn, pos = pos, rgnend = rgnend, name = name, idx = assigned }
    return assigned
  end,
  SetProjectMarker4 = function(_, idx, isrgn, pos, rgnend, name, _, flags)
    for _, x in ipairs(markers) do
      if x.isrgn == isrgn and x.idx == idx then
        x.pos = pos
        x.rgnend = rgnend
        if name ~= "" or (flags & 1) == 1 then x.name = name end
        return true
      end
    end
    return false
  end,
  DeleteProjectMarkerByIndex = function(_, i) table.remove(markers, i + 1); return true end,
  EnumProjects = function() return 0, proj_path end,
  Master_GetTempo = function() return bpm end,
  SetCurrentBPM = function(_, v) bpm = v; return true end,
  GetSetProjectNotes = function(_, is_set, val)
    if is_set then proj_notes = val end
    return proj_notes
  end,
  SetProjExtState = function(_, sec, k, v)
    ext_state[sec] = ext_state[sec] or {}
    if k == "" then ext_state[sec] = {}; return 0 end
    ext_state[sec][k] = v ~= "" and v or nil
    return 1
  end,
  GetProjExtState = function(_, sec, k)
    local t = ext_state[sec] or {}
    if t[k] == nil then return 0, "" end
    return 1, t[k]
  end,
  Main_SaveProject = function()
    assert(proj_path ~= "", "Main_SaveProject hung on untitled project")
  end,
  Main_SaveProjectEx = function(_, path)
    local f = io.open(path, "w")
    if f then f:write("<REAPER_PROJECT 0.1\\n>\\n"); f:close() end
  end,
  Main_openProject = function() end,
  IsProjectDirty = function() return 1 end,
  GetSetProjectInfo = function(_, k, v, is_set)
    if is_set then proj_info[k] = v end
    return proj_info[k] or 0
  end,
  GetSetProjectInfo_String = function(_, k, v, is_set)
    if is_set then proj_str[k] = v end
    return true, proj_str[k] or ""
  end,
  GetSet_LoopTimeRange = function(is_set, _, s, e)
    if is_set then loop_s, loop_e = s, e end
    return loop_s, loop_e
  end,
  GetTrackNumSends = function(tr) return #tr.sends end,
  CreateTrackSend = function(src, dst)
    src.sends[#src.sends + 1] = { dst = dst, vol = 1.0, mute = 0 }
    return #src.sends - 1
  end,
  GetTrackSendInfo_Value = function(tr, _, idx, k)
    local s = tr.sends[idx + 1]
    if k == "P_DESTTRACK" then return s.dst end
    if k == "D_VOL" then return s.vol end
    if k == "B_MUTE" then return s.mute end
    return 0
  end,
  SetTrackSendInfo_Value = function(tr, _, idx, k, v)
    if k == "D_VOL" then tr.sends[idx + 1].vol = v end
    return true
  end,
  RemoveTrackSend = function(tr, _, idx)
    table.remove(tr.sends, idx + 1)
    return true
  end,
  ValidatePtr = function(p) return type(p) == "table" end,
}
_G.__mock = {
  set_untitled = function() proj_path = "" end,
  add_empty_item = function(tr_idx, pos, len)
    local tr = tracks[tr_idx + 1]
    tr.items[#tr.items + 1] = { pos = pos, len = len, take = nil }
  end,
  add_null_src_item = function(tr_idx, pos, len)
    local tr = tracks[tr_idx + 1]
    tr.items[#tr.items + 1] = { pos = pos, len = len, take = { is_midi = false, src = nil } }
  end,
  set_fail_split = function(tr_idx, it_idx)
    tracks[tr_idx + 1].items[it_idx + 1].fail_split = true
  end,
  set_reject_fx_param = function(tr_idx, fx_idx)
    tracks[tr_idx + 1].fx[fx_idx + 1].reject_set = true
  end,
}
"""


def _run_entry_with_body(tmp_path: Path, body_code: str, stdlibs: list[str] | None = None, env_extra: dict | None = None) -> dict:
    lua = _lua_bin()
    run_dir = tmp_path / "run"
    run_dir.mkdir(parents=True, exist_ok=True)
    libs = "\n".join(read_text(f"lua/stdlib/{m}.lua") for m in (stdlibs or []))
    entry = read_text("lua/entry.lua")
    replaced, count = BODY_PAT.subn(lambda _: libs + "\nlocal function body()\n" + body_code + "\nend", entry)
    assert count == 1
    script_file = tmp_path / "harness.lua"
    script_file.write_text(MOCK_REAPER + "\n" + replaced, encoding="utf-8")
    env = dict(os.environ)
    env["RAC_RUN_DIR"] = str(run_dir)
    env.pop("RAC_SAVE_AS", None)
    env.pop("RAC_EXPECT_STATE_HASH", None)
    if env_extra:
        env.update(env_extra)
    proc = subprocess.run([lua, str(script_file)], capture_output=True, text=True, env=env, timeout=10)
    assert proc.returncode == 0, proc.stderr
    return json.loads((run_dir / "proof.json").read_text(encoding="utf-8"))


def test_b039_to_b045_luagen_validation_and_limits(tmp_path: Path):
    for bad_intent in ["not-dict", {"ops": "not-list"}, {"ops": ["not-dict"]}, {"ops": [{"op": "track.create", "args": {"a": 1}}]}]:
        with pytest.raises(TypeError):
            generate(bad_intent, tmp_path / "b039.lua")
    _gate("B039", not (tmp_path / "b039.lua").exists(), "Non-list ops/args accepted", "Validate intent/ops/args container types in generate()")

    for overflow_val in [1 << 63, -(1 << 63) - 1, 10**309]:
        with pytest.raises(ValueError):
            generate({"ops": [{"op": "track.set_volume_db", "args": [0, overflow_val]}]}, tmp_path / "b040.lua")
    with pytest.raises(ValueError):
        _lua_literal(1 << 80)
    _gate("B040", True, "64-bit integer overflow accepted", "Enforce signed 64-bit integer bounds in _lua_literal and _check_types")

    with pytest.raises(ValueError):
        _lua_literal({None: "boom"})
    with pytest.raises(ValueError):
        _lua_literal({float("nan"): "boom"})
    _gate("B041", True, "nil/NaN dict keys accepted", "Reject None and non-finite float keys in _lua_literal")

    for bad_nested in [
        {"op": "env.set_points_db", "args": [0, "Volume", [["bad"]]]},
        {"op": "env.set_points_db", "args": [0, "Volume", [[0.0, -6.0, 99]]]},
        {"op": "marker.add_batch", "args": [[[1, "bad_pos", "A"]]]},
        {"op": "render.set_config", "args": [{"unknown_key": 1}]},
        {"op": "render.set_config", "args": [{"srate": True}]},
    ]:
        with pytest.raises((TypeError, ValueError)):
            generate({"ops": [bad_nested]}, tmp_path / "b042.lua")
    _gate("B042", True, "Invalid nested op schemas accepted", "Validate inner element schemas in _check_nested")

    many_ops = [{"op": "track.create", "args": [0, f"T{i}"]} for i in range(250)]
    big_script = generate({"ops": many_ops}, tmp_path / "b043_250ops.lua")
    _gate(
        "B043",
        big_script.is_file() and "  local r_249 = " in big_script.read_text(encoding="utf-8"),
        "250-op generated script failed Lua 200-local limit",
        "Wrap each generated op in a do ... end lexical block",
    )

    before_tmps = set(Path("/tmp").glob("reacli_*.lua"))
    with pytest.raises(SyntaxError):
        from unittest.mock import patch

        with patch("rac.luagen.generator.validate", side_effect=SyntaxError("forced failure")):
            generate({"ops": []})
    after_tmps = set(Path("/tmp").glob("reacli_*.lua"))
    _gate("B044", after_tmps <= before_tmps, "Temporary /tmp/reacli_*.lua leaked on validate() failure", "Unlink temp target in except block")

    dedup = generate(
        {"modules": ["track", "track", "marker"], "ops": [{"op": "track.create", "args": [0, "x"]}]},
        tmp_path / "b045.lua",
    )
    txt = dedup.read_text(encoding="utf-8")
    _gate("B045", txt.count("function std_track.create(") == 1, "Duplicate stdlib modules pasted multiple times", "Deduplicate modules in generate()")
    with pytest.raises(FileNotFoundError):
        validate(tmp_path / "does_not_exist.lua")


def test_b046_to_b050_entry_json_save_and_state_hash(tmp_path: Path):
    cyc_proof = _run_entry_with_body(
        tmp_path / "b046",
        "local t = {}; t.self = t; RUN.result = t",
    )
    _gate(
        "B046",
        cyc_proof["status"] == "error" and "circular" in cyc_proof["error"]["message"],
        f"Circular table crashed proof encoding: {cyc_proof}",
        "Detect ancestor cycles in json_encode and wrap proof encoding in pcall",
    )

    sparse_proof = _run_entry_with_body(
        tmp_path / "b047",
        'RUN.result = { zero = { [0] = "z", [1] = "a" }, mixed = { [1] = "a", extra = "b" }, hole = { [1] = "a", [3] = "c" } }',
    )
    _gate(
        "B047",
        sparse_proof["status"] == "ok"
        and sparse_proof["result"]["zero"] == {"0": "z", "1": "a"}
        and sparse_proof["result"]["mixed"] == {"1": "a", "extra": "b"}
        and sparse_proof["result"]["hole"] == {"1": "a", "3": "c"},
        f"Non-contiguous or mixed Lua tables lost keys: {sparse_proof}",
        "Treat tables as JSON arrays only when keys are contiguous integers 1..count",
    )
    dup_key_proof = _run_entry_with_body(
        tmp_path / "b047_dup",
        'RUN.result = { [1] = "num", ["1"] = "str" }',
    )
    _gate("B047", dup_key_proof["status"] == "error", "Duplicate stringified keys silently overwrote each other", "Reject map[sk] collisions in json_encode")

    false_proof = _run_entry_with_body(tmp_path / "b048", "RUN.result = false")
    _gate(
        "B048",
        false_proof["status"] == "ok" and false_proof["result"] is False,
        f"RUN.result = false turned into null: {false_proof['result']!r}",
        "Check RUN.result == nil explicitly instead of RUN.result or JSON_NULL",
    )

    empty_save = _run_entry_with_body(tmp_path / "b049_empty", "RUN.result = { ok = true }", env_extra={"RAC_SAVE_AS": ""})
    _gate("B049", empty_save["status"] == "ok" and empty_save["save"] is None, "Empty RAC_SAVE_AS attempted save", "Treat empty RAC_SAVE_AS as nil")
    rel_save = _run_entry_with_body(tmp_path / "b049_rel", "RUN.result = { ok = true }", env_extra={"RAC_SAVE_AS": "relative/out.rpp"})
    _gate("B049", rel_save["status"] == "error" and rel_save["reason_code"] == "save_failed", "Relative RAC_SAVE_AS accepted", "Reject non-absolute RAC_SAVE_AS")

    base = _run_entry_with_body(
        tmp_path / "b050_base",
        'std_track.create(0, "A"); std_track.create(1, "B"); std_midi.create_item(0, 0.0, 2.0)',
        stdlibs=["track", "midi"],
    )
    changed = _run_entry_with_body(
        tmp_path / "b050_changed",
        'std_track.create(0, "A"); std_track.create(1, "B"); std_midi.create_item(0, 0.0, 2.0); std_midi.insert_note(0, 0, 60, 100, 0.0, 0.5)',
        stdlibs=["track", "midi"],
        env_extra={"RAC_EXPECT_STATE_HASH": base["state_hash"]},
    )
    _gate(
        "B050",
        changed["state_hash"] != base["state_hash"] and changed["reason_code"] == "completed",
        f"MIDI note insertion did not change state_hash ({changed['state_hash']})",
        "Include track item/MIDI/FX/envelope/send and project tempo/notes/render digests in collect_state()",
    )


def test_b051_to_b066_stdlib_contracts(tmp_path: Path):
    body = """
  reaper.SetTrackSelected(reaper.GetMasterTrack(0), true)
  std_track.create(0, "")
  local pan_db = std_env.set_points_db(0, "Pan", {{0.0, 0.0}})
  local ok_vol = std_env.set_points_db(0, "Volume", {{0.0, -6.0}})
  local bad_vol = std_env.set_points_db(0, "Volume", {{0.0, 999.0}})
  local pts_after_bad = std_env.count_points(0, "Volume")
  local bad_del = std_env.delete_range(0, "Volume", 5.0, 2.0)
  local master_still_sel = reaper.CountSelectedTracks2(0, true) == 1

  local fx1 = std_fx.add_by_name(0, "JS: utility/volume")
  local fx2 = std_fx.add_by_name(0, "JS: utility/volume")
  local fxp_oob = std_fx.set_param_normalized(0, 0, 99, 0.5)
  local fxp_nan = std_fx.set_param_normalized(0, 0, 0, 0/0)
  _G.__mock.set_reject_fx_param(0, 0)
  local fxp_rej = std_fx.set_param_normalized(0, 0, 0, 0.5)

  std_midi.create_item(0, 4.0, 6.0)
  local ins_slash = std_item.insert_media(0, "/", 4.0)
  _G.__mock.add_null_src_item(0, 8.0, 1.0)
  local ins_early = std_item.insert_media(0, "/tmp/clip.wav", 1.0)
  local neg_pos = std_item.set_position(0, 0, -1.0)
  local neg_fade = std_item.set_fade(0, 0, -0.1, 0.2)
  _G.__mock.set_fail_split(0, 0)
  local split_nil = std_item.split_at(0, 0, 1.5)

  std_marker.add(1, 2.0, "Verse")
  std_marker.add(1, 2.0, "")
  local mk_all = std_marker.get_all()
  local bad_rgn = std_marker.add_region(2, 5.0, 3.0, "Bad")
  local neg_mk = std_marker.add(-1, 1.0, "Neg")

  _G.__mock.add_empty_item(0, 0.2, 0.5)
  local midi_ok = std_midi.create_item(0, 2.0, 3.0)
  local midi_on_wav = std_midi.insert_note(0, ins_early.value.item_index, 60, 100, 1.0, 1.5)
  local midi_bad_pitch = std_midi.insert_note(0, midi_ok.value.item_index, 200, 100, 2.0, 2.5)

  std_project.set_ext_state("k1", "v1")
  local wipe_attempt = std_project.set_ext_state("", "x")
  local ext_k1 = std_project.get_ext_state("k1")
  local ext_miss = std_project.get_ext_state("missing")
  local bad_bpm = std_project.set_tempo(0)
  _G.__mock.set_untitled()
  local untitled_save = std_project.save()

  std_render.set_config({ pattern = "old_pat" })
  std_render.set_config({ bounds = 0, t0 = 1.0, t1 = 5.0, output_file = "/tmp/final.wav", channels = 2, srate = 44100 })
  local rcfg = std_render.get_config()

  local self_send = std_routing.create_send(0, 0)
  std_track.create(1, "Track 1")
  std_routing.create_send(0, 1)
  local neg_send = std_routing.set_send_volume(0, 0, -0.5)
  local sends = std_routing.list_sends(0)

  local oob_tr = std_track.create(99, "TooFar")
  local bad_col = std_track.set_color(0, 300, 0, 0)
  local nan_pan = std_track.set_pan(0, 0/0)
  local snap_p = std_snapshot.project()

  local null_src_take = std_take.source_info(0, 4)
  local midi_src_take = std_take.source_info(0, midi_ok.value.item_index)
  local nan_rate = std_take.set_rate(0, midi_ok.value.item_index, 0/0)

  RUN.result = {
    pan_db = pan_db, ok_vol = ok_vol, bad_vol = bad_vol, pts = pts_after_bad.value,
    bad_del = bad_del, master_still_sel = master_still_sel,
    fx1 = fx1, fx2 = fx2, fxp_oob = fxp_oob, fxp_nan = fxp_nan, fxp_rej = fxp_rej,
    ins_slash = ins_slash, ins_early = ins_early, neg_pos = neg_pos, neg_fade = neg_fade, split_nil = split_nil,
    mk_all = mk_all.value, bad_rgn = bad_rgn, neg_mk = neg_mk,
    midi_ok = midi_ok, midi_on_wav = midi_on_wav, midi_bad_pitch = midi_bad_pitch,
    wipe_attempt = wipe_attempt, ext_k1 = ext_k1, ext_miss = ext_miss, bad_bpm = bad_bpm, untitled_save = untitled_save,
    rcfg = rcfg.value, self_send = self_send, neg_send = neg_send, sends = sends.value,
    oob_tr = oob_tr, bad_col = bad_col, nan_pan = nan_pan, snap_p = snap_p.value,
    track_count = reaper.CountTracks(0),
    null_src_take = null_src_take, midi_src_take = midi_src_take, nan_rate = nan_rate,
  }
"""
    proof = _run_entry_with_body(
        tmp_path,
        body,
        stdlibs=["env", "fx", "item", "marker", "midi", "project", "render", "routing", "snapshot", "take", "track"],
    )
    assert proof["status"] == "ok", proof
    r = proof["result"]
    _gate("B051", not r["pan_db"]["ok"], "Pan envelope accepted dB math", "Reject Pan/Mute in set_points_db and db_to_raw")
    _gate("B052", r["ok_vol"]["ok"] and not r["bad_vol"]["ok"] and r["pts"] == 1 and not r["bad_del"]["ok"], "Invalid env points wiped existing points or delete_range accepted t1>=t2", "Validate points before clearing envelope")
    _gate("B053", r["master_still_sel"] is True, "Master track selection lost during get_or_create/insert_media", "Use CountSelectedTracks2(0, true) and GetSelectedTrack2(0, i, true)")
    _gate("B054", r["fx1"]["ok"] and r["fx2"]["ok"] and r["fx2"]["value"]["existed"] is True, "JSFX duplicated on repeat add_by_name", "Query TrackFX_AddByName(..., 0) before instantiating")
    _gate("B055", not r["fxp_oob"]["ok"] and not r["fxp_nan"]["ok"] and not r["fxp_rej"]["ok"], "Invalid FX param index/norm or failed SetParamNormalized ignored", "Validate param_idx, norm [0..1], and return boolean")
    _gate("B056", not r["neg_pos"]["ok"] and not r["neg_fade"]["ok"], "Negative item pos/fade accepted", "Reject negative/NaN pos and fades")
    _gate("B057", not r["split_nil"]["ok"], "SplitMediaItem returning nil reported ok=true", "Check right ~= nil and scan actual item index")
    _gate("B058", not r["ins_slash"]["ok"] and r["ins_early"]["ok"] and r["ins_early"]["value"]["item_index"] == 0, f"insert_media '/' matched or wrong index: {r['ins_early']}", "Validate basename and locate inserted MediaItem pointer")
    _gate("B059", r["mk_all"][0]["name"] == "" and not r["bad_rgn"]["ok"] and not r["neg_mk"]["ok"], f"Marker clear/bounds failed: {r['mk_all']}", "Use SetProjectMarker4 flags=1 for empty name and validate bounds")
    _gate("B060", r["midi_ok"]["ok"] and r["midi_ok"]["value"]["item_index"] == 2, f"midi.create_item crashed on 0-take item or wrong index: {r['midi_ok']}", "Guard nil take before TakeIsMIDI and locate created item")
    _gate("B061", not r["midi_on_wav"]["ok"] and not r["midi_bad_pitch"]["ok"], "MIDI note accepted on WAV take or pitch > 127", "Check TakeIsMIDI and MIDI 0..127 bounds")
    _gate("B062", not r["wipe_attempt"]["ok"] and r["ext_k1"]["value"] == "v1" and r["ext_miss"]["exists"] is False and not r["bad_bpm"]["ok"] and not r["untitled_save"]["ok"], "project.lua ext_state/tempo/untitled save contract broken", "Reject empty key, return exists flag, validate bpm>0, guard untitled save")
    _gate("B063", r["rcfg"]["start_pos"] == 1.0 and r["rcfg"]["end_pos"] == 5.0 and r["rcfg"]["pattern"] == "", f"render.set_config missed RENDER_STARTPOS/ENDPOS or stale pattern: {r['rcfg']}", "Set RENDER_STARTPOS/ENDPOS and clear stale RENDER_PATTERN on file path")
    _gate("B064", not r["self_send"]["ok"] and not r["neg_send"]["ok"] and r["sends"][0]["dst_track"] == 1, f"routing self-send/volume/dst_track failed: {r['sends']}", "Forbid src==dst, negative volume, and include dst_track in list_sends")
    _gate("B065", r["track_count"] == 2 and not r["oob_tr"]["ok"] and not r["bad_col"]["ok"] and not r["nan_pan"]["ok"] and "region_end" in r["snap_p"]["markers"][0], "track/snapshot contract failed", "Use P_NAME instead of synthesized GetTrackName and validate bounds")
    _gate("B066", not r["null_src_take"]["ok"] and r["midi_src_take"]["value"]["length_is_qn"] is True and not r["nan_rate"]["ok"], "take.source_info/set_rate failed on null source or lengthIsQN", "Guard nil source and return length_is_qn")


def test_b067_and_b068_knowledge_extractors():
    sample_html = (
        '<a name="my_getViewport"><hr></a><br>'
        '<div class="l_func"><code>reaper.my_getViewport(<i>integer</i>r.left, <i>integer</i> sr.top)</code></div>'
        '<div class="p_func">py</div>Viewport helper.<h2>ReaScript/EEL2 Built-in Function List</h2>'
        '<a name="lua_defer"><hr></a><br>'
        '<div class="l_func"><code>defer(function)</code></div>'
        '<div class="p_func">py</div>Builtin defer.'
    )
    extracted = extract_api_html(sample_html, "sample.html", "2026-12-06")
    vp = extracted["functions"]["my_getViewport"]
    _gate(
        "B067",
        "lua_defer" not in extracted["functions"]
        and vp["params"] == [{"type": "integer", "name": "r.left"}, {"type": "integer", "name": "sr.top"}]
        and "Built-in" not in vp["description"],
        f"extract_api failed on adjacent tags, dotted params, or section leak: {extracted}",
        "Separate adjacent closing tags, match dotted param names, and stop descriptions at section headers",
    )
    bundled_api = json.loads(asset("knowledge/api_index.json").read_text(encoding="utf-8"))
    _gate(
        "B067",
        "lua_defer" not in bundled_api["functions"]
        and bundled_api["functions"]["my_getViewport"]["params"][0]["type"] == "integer"
        and "Built-in" not in bundled_api["functions"]["ViewPrefs"]["description"],
        "Bundled api_index.json still contains B067 artifacts",
        "Regenerate/sanitize bundled api_index.json",
    )

    with pytest.raises(SyntaxError):
        TSLiteralParser('"abc\\').parse_value()
    parsed = TSLiteralParser('{ `k`: "\\u0041\\x42", 0: 0x10 }').parse_value()
    _gate(
        "B068",
        parsed == {"k": "AB", "0": 16},
        f"TSLiteralParser failed unicode/hex/backtick/numeric keys: {parsed}",
        "Handle \\uXXXX, \\xNN, hex ints, and backtick/numeric object keys",
    )
    ts_src = "export const DOC_DATA_EXTRA = [999];\nexport const DOC_DATA = [1];\n"
    _gate(
        "B068",
        extract_const(ts_src, "DOC_DATA") == [1],
        "extract_const matched prefix const DOC_DATA_EXTRA",
        "Anchor const_name with negative identifier lookahead",
    )
    md = build_annotated_md(
        {"key": "<REAPER_PROJECT 0.1", "values": '"7.77">', "children": [{"key": "<MASTERFXLIST>", "children": []}]},
        "abc1234",
        "2026-12-06",
    )
    _gate(
        "B068",
        "<MASTERFXLIST>" not in md and '>"' not in md,
        f"render_tree emitted duplicate '>' on chunk header: {md}",
        "Strip pre-closed '>' from chunk header key/values in render_tree",
    )
