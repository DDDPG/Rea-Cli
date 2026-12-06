local function track(index) return assert(reaper.GetTrack(0, index)) end
local function item(index) return assert(reaper.GetTrackMediaItem(track(index), 0)) end
local step_number = 0

demo_checkpoint = function(label, fx_track)
  if not DEMO_STEPS then return end
  for key in pairs(RUN.result or {}) do assert(not key:match("_error$"), key) end
  for i = 0, reaper.CountTracks(0) - 1 do reaper.SetMediaTrackInfo_Value(track(i), "I_HEIGHTOVERRIDE", 62) end
  reaper.GetSet_ArrangeView2(0, true, 0, 0, 0, 17); reaper.TrackList_AdjustWindows(false); reaper.UpdateArrange()
  step_number = step_number + 1
  local fn = string.format("%03d-%s.rpp", step_number, label); local path = DEMO_ROOT .. "/steps/" .. fn
  reaper.Main_SaveProjectEx(0, path, 4); local s = assert(io.open(path, "r"), "Checkpoint was not saved: " .. fn); s:close()
  local m = assert(io.open(DEMO_ROOT .. "/steps/index.jsonl", "a"))
  m:write(json_encode({ file = fn, label = label, tracks = reaper.CountTracks(0), items = reaper.CountMediaItems(0), fx_track = fx_track }), "\n"); m:close()
end

local function parse_display_number(raw)
  if type(raw) ~= "string" then return nil end
  local norm = raw:gsub(",", "."); if norm:lower():find("-inf", 1, true) then return -150.0 end
  local ns, unit = norm:match("^%s*([+-]?%d+%.?%d*)%s*([A-Za-z]*)")
  if not ns then ns, unit = norm:match("([+-]?%d+%.?%d*)%s*([A-Za-z]*)") end
  local val = ns and tonumber(ns) or nil
  return (val and unit and unit:lower() == "khz") and (val * 1000.0) or val
end

local function parameter(tr, fx, name)
  for p = 0, reaper.TrackFX_GetNumParams(tr, fx) - 1 do
    local _, found = reaper.TrackFX_GetParamName(tr, fx, p, ""); if found == name then return p end
  end
  error("Missing FX parameter: " .. name)
end

local function display_value(tr, fx, name)
  local _, v = reaper.TrackFX_GetFormattedParamValue(tr, fx, parameter(tr, fx, name), "")
  return assert(parse_display_number(v), "Non-numeric FX parameter: " .. name .. " = " .. tostring(v))
end

local function set_raw(tr, fx, name, value) assert(reaper.TrackFX_SetParam(tr, fx, parameter(tr, fx, name), value)) end

local function set_display(tr, fx, name, target, tol)
  local tolerance, p = tol or 0.06, parameter(tr, fx, name)
  assert(reaper.TrackFX_SetParamNormalized(tr, fx, p, 0.0)); local v0 = display_value(tr, fx, name)
  if math.abs(v0 - target) <= tolerance then return end
  assert(reaper.TrackFX_SetParamNormalized(tr, fx, p, 1.0)); local v1 = display_value(tr, fx, name)
  if math.abs(v1 - target) <= tolerance then return end
  local asc, lo, hi, best_n, best_e = v1 >= v0, 0.0, 1.0, 0.5, math.huge
  for _ = 1, 32 do
    local mid = (lo + hi) / 2.0; assert(reaper.TrackFX_SetParamNormalized(tr, fx, p, mid))
    local cur = display_value(tr, fx, name); local err = math.abs(cur - target)
    if err < best_e then best_e, best_n = err, mid end
    if err <= 1e-6 then return end
    if (asc and cur < target) or ((not asc) and cur > target) then lo = mid else hi = mid end
  end
  assert(reaper.TrackFX_SetParamNormalized(tr, fx, p, best_n))
  if best_e > tolerance then error("Unable to set FX parameter: " .. name .. " (err=" .. tostring(best_e) .. ")") end
end

local function require_fx(tr, name)
  local fx = reaper.TrackFX_GetByName(tr, name, false); assert(fx >= 0, "Missing built-in " .. name)
  assert(reaper.TrackFX_GetEnabled(tr, fx) and not reaper.TrackFX_GetOffline(tr, fx)); return fx
end

local function build_effects()
  assert(std_fx.add_by_name(5, "ReaEQ (Cockos)").ok); local eq = require_fx(track(5), "ReaEQ (Cockos)"); demo_checkpoint("melody-insert-reaeq", 5)
  assert(reaper.TrackFX_SetEQParam(track(5), eq, 0, 0, 0, 100, false))
  local bands = {}
  for p = 0, reaper.TrackFX_GetNumParams(track(5), eq) - 1 do
    local ok, kind, idx = reaper.TrackFX_GetEQParam(track(5), eq, p); if ok and kind >= 0 then bands[kind .. ":" .. idx] = { kind, idx } end
  end
  for _, b in pairs(bands) do assert(reaper.TrackFX_SetEQBandEnabled(track(5), eq, b[1], b[2], b[1] == 0 and b[2] == 0)) end
  demo_checkpoint("melody-lowcut-100hz", 5)

  assert(std_fx.add_by_name(4, "ReaVerbate (Cockos)").ok); local verb = require_fx(track(4), "ReaVerbate (Cockos)"); demo_checkpoint("chords-insert-reaverbate", 4)
  set_display(track(4), verb, "Room size", 90); set_raw(track(4), verb, "Dampening", 0.2); set_raw(track(4), verb, "Wet", 10 ^ (-12 / 20)); set_raw(track(4), verb, "Dry", 1)
  demo_checkpoint("chords-long-reverb", 4)

  assert(std_fx.add_by_name(3, "ReaComp (Cockos)").ok); local comp = require_fx(track(3), "ReaComp (Cockos)"); demo_checkpoint("bass-insert-reacomp", 3)
  set_raw(track(3), comp, "Threshold", 10 ^ (-15 / 20)); demo_checkpoint("bass-threshold-minus15db", 3)
  set_raw(track(3), comp, "Wet", 10 ^ (3 / 20)); set_raw(track(3), comp, "Dry", 0); set_raw(track(3), comp, "Auto Make Up Gain", 0)
  demo_checkpoint("bass-makeup-plus3db", 3)

  local master = reaper.GetMasterTrack(0)
  if reaper.TrackFX_GetByName(master, "ReaLimit (Cockos)", false) < 0 then assert(reaper.TrackFX_AddByName(master, "ReaLimit (Cockos)", false, -1) >= 0) end
  local limit = require_fx(master, "ReaLimit (Cockos)"); demo_checkpoint("master-insert-realimit", "master")
  set_display(master, limit, "Threshold", -4.5); demo_checkpoint("master-threshold-minus4-5db", "master")
  set_display(master, limit, "Ceiling", -1); demo_checkpoint("master-ceiling-minus1db", "master")
end

local function inspect_effects()
  local eq, hz = require_fx(track(5), "ReaEQ (Cockos)"), nil
  for p = 0, reaper.TrackFX_GetNumParams(track(5), eq) - 1 do
    local ok, k, i, pr = reaper.TrackFX_GetEQParam(track(5), eq, p)
    if ok and k == 0 and i == 0 and pr == 0 then
      assert(reaper.TrackFX_GetEQBandEnabled(track(5), eq, 0, 0)); local _, v = reaper.TrackFX_GetFormattedParamValue(track(5), eq, p, ""); hz = assert(parse_display_number(v))
    end
  end
  assert(hz, "Missing enabled high-pass band")
  local comp, verb, master = require_fx(track(3), "ReaComp (Cockos)"), require_fx(track(4), "ReaVerbate (Cockos)"), reaper.GetMasterTrack(0)
  local limit, enabled = require_fx(master, "ReaLimit (Cockos)"), 0
  for _, pair in ipairs({ { track(5), eq }, { track(4), verb }, { track(3), comp }, { master, limit } }) do
    if reaper.TrackFX_GetEnabled(pair[1], pair[2]) and not reaper.TrackFX_GetOffline(pair[1], pair[2]) then enabled = enabled + 1 end
  end
  return { enabled = enabled, melody_lowcut_hz = hz, bass_threshold_db = display_value(track(3), comp, "Threshold"), bass_makeup_db = display_value(track(3), comp, "Wet"), bass_auto_makeup = reaper.TrackFX_GetParam(track(3), comp, parameter(track(3), comp, "Auto Make Up Gain")), reverb_room_size = display_value(track(4), verb, "Room size"), reverb_wet_db = display_value(track(4), verb, "Wet"), master_threshold_db = display_value(master, limit, "Threshold"), master_ceiling_db = display_value(master, limit, "Ceiling") }
end

local function build_details()
  reaper.SetMediaTrackInfo_Value(track(0), "I_FOLDERDEPTH", 1); reaper.SetMediaTrackInfo_Value(track(2), "I_FOLDERDEPTH", -1)
  for i = 0, 6 do reaper.SetMediaTrackInfo_Value(track(i), "I_HEIGHTOVERRIDE", 62) end
  demo_checkpoint("rhythm-folder")
  assert(std_take.set_name(4, 0, "Warm triads").ok)
  local first, second = reaper.GetActiveTake(item(4)), assert(reaper.AddTakeToMediaItem(item(4)))
  local tmp = assert(reaper.CreateNewMIDIItemInProj(track(4), 0, 16, false)); local tmp_tk = reaper.GetActiveTake(tmp)
  local src = reaper.GetMediaItemTake_Source(tmp_tk); reaper.SetMediaItemTake_Source(tmp_tk, reaper.PCM_Source_CreateFromType("MIDI"))
  reaper.SetMediaItemTake_Source(second, src); reaper.DeleteTrackMediaItem(track(4), tmp)
  local _, count = reaper.MIDI_CountEvts(first)
  for i = 0, count - 1 do
    local ok, _, _, sp, ep, ch, pt, vl = reaper.MIDI_GetNote(first, i); assert(ok)
    assert(reaper.MIDI_InsertNote(second, false, false, sp, ep, ch, pt + 12, vl, true))
  end
  reaper.MIDI_Sort(second); reaper.GetSetMediaItemTakeInfo_String(second, "P_NAME", "Bright octave / alternate", true)
  reaper.SetActiveTake(first); reaper.SetMediaItemInfo_Value(item(4), "B_ALLTAKESPLAY", 0)
  assert(std_take.set_name(5, 0, "16 notes / built-in ReaSynth").ok); demo_checkpoint("chords-alternate-take")
  assert(std_env.get_or_create(3, "Pan").ok); local pan = assert(reaper.GetTrackEnvelopeByName(track(3), "Pan"))
  reaper.DeleteEnvelopePointRange(pan, -1, 1000)
  for _, pt in ipairs({ { 0, -0.3 }, { 8, 0.3 }, { 16, 0 } }) do assert(reaper.InsertEnvelopePoint(pan, pt[1], pt[2], 0, 0, false, true)) end
  reaper.Envelope_SortPoints(pan); reaper.SetMediaTrackInfo_Value(track(3), "I_AUTOMODE", 1); reaper.SetMediaTrackInfo_Value(track(4), "I_AUTOMODE", 1)
  reaper.SetTrackSendInfo_Value(track(4), 0, 0, "D_VOL", 0.25); demo_checkpoint("bass-pan-envelope-and-send-level")
  reaper.GetSet_LoopTimeRange(true, false, 0, 16, false)
  for k, v in pairs({ RENDER_BOUNDSFLAG = 0, RENDER_STARTPOS = 0, RENDER_ENDPOS = 24, RENDER_TAILFLAG = 0, RENDER_CHANNELS = 2, RENDER_SRATE = 22050 }) do reaper.GetSetProjectInfo(0, k, v, true) end
  reaper.GetSetProjectInfo_String(0, "RENDER_FORMAT", "ZXZhdxAAAA==", true); reaper.GetSetProjectInfo_String(0, "RENDER_FILE", "", true); reaper.GetSetProjectInfo_String(0, "RENDER_PATTERN", "Show-Session", true)
  reaper.GetSetProjectNotes(0, true, "Rea-Cli show demo | 120 BPM | 8 bars\nPress Play: MIDI drives REAPER built-in ReaSynth; no media files required.\nRhythm is a folder; Pulse is split at 8s. Chords has two takes: select it and press T.\nChords: volume automation; Bass: pan automation. Parallel bus receives Chords.\nMelody: ReaEQ 100 Hz low cut. Chords: long ReaVerbate insert.\nBass: ReaComp -15 dB threshold, +3 dB manual makeup. Master: ReaLimit -4.5 dB threshold.\nFolders, alternate take and pan envelope use custom Lua through rac, not high-level ops.")
  reaper.SetEditCurPos(0, false, false); reaper.GetSet_ArrangeView2(0, true, 0, 0, 0, 17); reaper.TrackList_AdjustWindows(false); reaper.UpdateArrange()
end

local function inspect_demo()
  local names, folders, items = {}, {}, {}
  for i = 0, reaper.CountTracks(0) - 1 do
    local _, n = reaper.GetSetMediaTrackInfo_String(track(i), "P_NAME", "", false)
    names[#names + 1], folders[#folders + 1], items[#items + 1] = n, reaper.GetMediaTrackInfo_Value(track(i), "I_FOLDERDEPTH"), reaper.CountTrackMediaItems(track(i))
  end
  local _, take_name = reaper.GetSetMediaItemTakeInfo_String(reaper.GetActiveTake(item(4)), "P_NAME", "", false)
  local _, notes = reaper.MIDI_CountEvts(reaper.GetActiveTake(item(5))); local _, markers, regions = reaper.CountProjectMarkers(0)
  local volume, pan = assert(reaper.GetTrackEnvelopeByName(track(4), "Volume")), assert(reaper.GetTrackEnvelopeByName(track(3), "Pan"))
  local _, dest_name = reaper.GetSetMediaTrackInfo_String(reaper.GetTrackSendInfo_Value(track(4), 0, 0, "P_DESTTRACK"), "P_NAME", "", false)
  local ext_sources, synths = 0, 0
  for ti = 1, 5 do
    local _, fxname = reaper.TrackFX_GetFXName(track(ti), 0, ""); assert(fxname:find("ReaSynth", 1, true), "missing built-in ReaSynth"); synths = synths + 1
    for ii = 0, reaper.CountTrackMediaItems(track(ti)) - 1 do
      local it = reaper.GetTrackMediaItem(track(ti), ii)
      for tk = 0, reaper.CountTakes(it) - 1 do
        local take = reaper.GetTake(it, tk); assert(reaper.TakeIsMIDI(take), "demo take is not MIDI")
        if reaper.GetMediaSourceFileName(reaper.GetMediaItemTake_Source(take), "") ~= "" then ext_sources = ext_sources + 1 end
      end
    end
  end
  local _, alt_notes = reaper.MIDI_CountEvts(reaper.GetTake(item(4), 1))
  RUN.result = { names = names, folders = folders, items = items, takes = reaper.CountTakes(item(4)), active_take = take_name, midi_notes = notes, midi_muted = reaper.GetMediaTrackInfo_Value(track(5), "B_MUTE") == 1, volume_points = reaper.CountEnvelopePoints(volume), pan_points = reaper.CountEnvelopePoints(pan), sends = reaper.GetTrackNumSends(track(4), 0), send_destination = dest_name, markers = markers, regions = regions, tempo = reaper.Master_GetTempo(), external_sources = ext_sources, synths = synths, alternate_notes = alt_notes, effects = inspect_effects(), resource = reaper.GetResourcePath() }
end
