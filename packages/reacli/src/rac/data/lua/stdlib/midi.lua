std_midi = std_midi or {}
local function _log(l, k, m) if l then l(k, m) end end
local function _fin(x) return type(x) == "number" and x == x and math.abs(x) ~= math.huge end
local function _int(x) return type(x) == "number" and math.type(x) == "integer" end
local function _bad(r) return { ok = false, reason = "blocked:" .. r } end
local function _midi_take(ti, ii)
  local tr = (_int(ti) and ti >= 0) and reaper.GetTrack(0, ti) or nil; if not tr then return nil, _bad("no_track_at_index") end
  local it = (_int(ii) and ii >= 0) and reaper.GetTrackMediaItem(tr, ii) or nil; if not it then return nil, _bad("item_not_found") end
  local tk = reaper.GetActiveTake(it); return (tk and reaper.TakeIsMIDI(tk)) and tk or nil, (tk and reaper.TakeIsMIDI(tk)) and nil or _bad("not_midi_take")
end

function std_midi.create_item(ti, s0, s1, log)
  if not _int(ti) or ti < 0 then return _bad("no_track_at_index") end
  if not _fin(s0) or not _fin(s1) or s0 < 0 or s1 <= s0 then return _bad("invalid_time_range") end
  local tr = reaper.GetTrack(0, ti); if not tr then return _bad("no_track_at_index") end
  for i = 0, reaper.CountTrackMediaItems(tr) - 1 do
    local it = reaper.GetTrackMediaItem(tr, i); local pos, len, tk = reaper.GetMediaItemInfo_Value(it, "D_POSITION"), reaper.GetMediaItemInfo_Value(it, "D_LENGTH"), reaper.GetActiveTake(it)
    if tk and reaper.TakeIsMIDI(tk) and math.abs(pos - s0) < 0.001 and math.abs(pos + len - s1) < 0.001 then
      _log(log, "info", "midi.create_item: found existing at item[" .. i .. "]"); return { ok = true, value = { item_index = i, existed = true }, affected = { { kind = "item", track = ti, item = i } } }
    end
  end
  local it = reaper.CreateNewMIDIItemInProj(tr, s0, s1, false); if not it then return _bad("midi_create_failed") end
  local idx = reaper.CountTrackMediaItems(tr) - 1; for i = 0, idx do if reaper.GetTrackMediaItem(tr, i) == it then idx = i; break end end
  _log(log, "info", "midi.create_item track=" .. ti .. " [" .. s0 .. "," .. s1 .. "]"); return { ok = true, value = { item_index = idx, existed = false }, affected = { { kind = "item", track = ti, item = idx } } }
end

function std_midi.insert_note(ti, ii, pitch, vel, s0, s1, log)
  if not _int(pitch) or pitch < 0 or pitch > 127 then return _bad("invalid_midi_pitch") end
  if not _int(vel) or vel < 1 or vel > 127 then return _bad("invalid_midi_velocity") end
  if not _fin(s0) or not _fin(s1) or s0 < 0 or s1 <= s0 then return _bad("invalid_time_range") end
  local tk, err = _midi_take(ti, ii); if not tk then return err end
  local ps, pe = reaper.MIDI_GetPPQPosFromProjTime(tk, s0), reaper.MIDI_GetPPQPosFromProjTime(tk, s1)
  for i = 0, select(2, reaper.MIDI_CountEvts(tk)) - 1 do
    local _, _, _, s, _, _, p = reaper.MIDI_GetNote(tk, i)
    if p == pitch and math.abs(s - ps) < 0.5 then
      reaper.MIDI_SetNote(tk, i, false, false, ps, pe, 0, pitch, vel, true); reaper.MIDI_Sort(tk)
      _log(log, "info", "midi.insert_note: update existing pitch=" .. pitch); return { ok = true, value = { updated = true }, affected = { { kind = "midi_note", track = ti, item = ii } } }
    end
  end
  reaper.MIDI_InsertNote(tk, false, false, ps, pe, 0, pitch, vel, true); reaper.MIDI_Sort(tk)
  _log(log, "info", "midi.insert_note pitch=" .. pitch .. " [" .. s0 .. "," .. s1 .. "]"); return { ok = true, value = { updated = false }, affected = { { kind = "midi_note", track = ti, item = ii } } }
end

function std_midi.insert_cc(ti, ii, cc_num, val, at_sec, log)
  if not _int(cc_num) or cc_num < 0 or cc_num > 127 then return _bad("invalid_midi_cc") end
  if not _int(val) or val < 0 or val > 127 then return _bad("invalid_midi_cc_value") end
  if not _fin(at_sec) or at_sec < 0 then return _bad("invalid_time") end
  local tk, err = _midi_take(ti, ii); if not tk then return err end
  local ppq = reaper.MIDI_GetPPQPosFromProjTime(tk, at_sec)
  for i = 0, select(3, reaper.MIDI_CountEvts(tk)) - 1 do
    local _, _, _, ppos, _, _, cnum = reaper.MIDI_GetCC(tk, i)
    if cnum == cc_num and math.abs(ppos - ppq) < 0.5 then
      reaper.MIDI_SetCC(tk, i, false, false, ppq, 0xB0, 0, cc_num, val, true); reaper.MIDI_Sort(tk); return { ok = true, value = { updated = true }, affected = { { kind = "midi_cc", track = ti, item = ii } } }
    end
  end
  reaper.MIDI_InsertCC(tk, false, false, ppq, 0xB0, 0, cc_num, val); reaper.MIDI_Sort(tk); return { ok = true, value = { updated = false }, affected = { { kind = "midi_cc", track = ti, item = ii } } }
end

function std_midi.count_events(ti, ii, log)
  local tk, err = _midi_take(ti, ii); if not tk then return err end
  local _, notes, ccs, texts = reaper.MIDI_CountEvts(tk); return { ok = true, value = { notes = notes, ccs = ccs, text_events = texts } }
end
