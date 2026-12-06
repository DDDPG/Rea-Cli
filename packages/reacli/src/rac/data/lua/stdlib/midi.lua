std_midi = std_midi or {}

local function _log(log, level, msg) if log then log(level, msg) end end

local function _finite(x)
  return type(x) == "number" and x == x and math.abs(x) ~= math.huge
end

local function _is_int(x)
  return type(x) == "number" and math.type(x) == "integer"
end

local function _midi_take(track_idx, item_idx)
  if not _is_int(track_idx) or track_idx < 0 then
    return nil, "blocked:no_track_at_index"
  end
  local tr = reaper.GetTrack(0, track_idx)
  if not tr then return nil, "blocked:no_track_at_index" end
  if not _is_int(item_idx) or item_idx < 0 then
    return nil, "blocked:item_not_found"
  end
  local item = reaper.GetTrackMediaItem(tr, item_idx)
  if not item then return nil, "blocked:item_not_found" end
  local take = reaper.GetActiveTake(item)
  if not take or not reaper.TakeIsMIDI(take) then
    return nil, "blocked:not_midi_take"
  end
  return take, nil
end

function std_midi.create_item(track_idx, start_sec, end_sec, log)
  if not _is_int(track_idx) or track_idx < 0 then
    return { ok = false, reason = "blocked:no_track_at_index" }
  end
  if not _finite(start_sec) or not _finite(end_sec) or start_sec < 0 or end_sec <= start_sec then
    return { ok = false, reason = "blocked:invalid_time_range" }
  end
  local tr = reaper.GetTrack(0, track_idx)
  if not tr then return { ok = false, reason = "blocked:no_track_at_index" } end
  for i = 0, reaper.CountTrackMediaItems(tr) - 1 do
    local it = reaper.GetTrackMediaItem(tr, i)
    local pos = reaper.GetMediaItemInfo_Value(it, "D_POSITION")
    local len = reaper.GetMediaItemInfo_Value(it, "D_LENGTH")
    local take = reaper.GetActiveTake(it)
    if take and reaper.TakeIsMIDI(take) and math.abs(pos - start_sec) < 0.001 and math.abs(pos + len - end_sec) < 0.001 then
      _log(log, "info", "midi.create_item: found existing at item[" .. i .. "]")
      return {
        ok = true,
        value = { item_index = i, existed = true },
        affected = { { kind = "item", track = track_idx, item = i } },
      }
    end
  end
  local item = reaper.CreateNewMIDIItemInProj(tr, start_sec, end_sec, false)
  if not item then
    return { ok = false, reason = "blocked:midi_create_failed" }
  end
  local idx = reaper.CountTrackMediaItems(tr) - 1
  for i = 0, reaper.CountTrackMediaItems(tr) - 1 do
    if reaper.GetTrackMediaItem(tr, i) == item then
      idx = i
      break
    end
  end
  _log(log, "info", "midi.create_item track=" .. track_idx .. " [" .. start_sec .. "," .. end_sec .. "]")
  return {
    ok = true,
    value = { item_index = idx, existed = false },
    affected = { { kind = "item", track = track_idx, item = idx } },
  }
end

function std_midi.insert_note(track_idx, item_idx, pitch, vel, start_sec, end_sec, log)
  if not _is_int(pitch) or pitch < 0 or pitch > 127 then
    return { ok = false, reason = "blocked:invalid_midi_pitch" }
  end
  if not _is_int(vel) or vel < 1 or vel > 127 then
    return { ok = false, reason = "blocked:invalid_midi_velocity" }
  end
  if not _finite(start_sec) or not _finite(end_sec) or start_sec < 0 or end_sec <= start_sec then
    return { ok = false, reason = "blocked:invalid_time_range" }
  end
  local take, err = _midi_take(track_idx, item_idx)
  if not take then return { ok = false, reason = err } end
  local ppq_start = reaper.MIDI_GetPPQPosFromProjTime(take, start_sec)
  local ppq_end = reaper.MIDI_GetPPQPosFromProjTime(take, end_sec)
  for i = 0, select(2, reaper.MIDI_CountEvts(take)) - 1 do
    local _, _, _, s, _, _, p = reaper.MIDI_GetNote(take, i)
    if p == pitch and math.abs(s - ppq_start) < 0.5 then
      reaper.MIDI_SetNote(take, i, false, false, ppq_start, ppq_end, 0, pitch, vel, true)
      reaper.MIDI_Sort(take)
      _log(log, "info", "midi.insert_note: update existing pitch=" .. pitch)
      return {
        ok = true,
        value = { updated = true },
        affected = { { kind = "midi_note", track = track_idx, item = item_idx } },
      }
    end
  end
  reaper.MIDI_InsertNote(take, false, false, ppq_start, ppq_end, 0, pitch, vel, true)
  reaper.MIDI_Sort(take)
  _log(log, "info", "midi.insert_note pitch=" .. pitch .. " [" .. start_sec .. "," .. end_sec .. "]")
  return {
    ok = true,
    value = { updated = false },
    affected = { { kind = "midi_note", track = track_idx, item = item_idx } },
  }
end

function std_midi.insert_cc(track_idx, item_idx, cc_num, val, at_sec, log)
  if not _is_int(cc_num) or cc_num < 0 or cc_num > 127 then
    return { ok = false, reason = "blocked:invalid_midi_cc" }
  end
  if not _is_int(val) or val < 0 or val > 127 then
    return { ok = false, reason = "blocked:invalid_midi_cc_value" }
  end
  if not _finite(at_sec) or at_sec < 0 then
    return { ok = false, reason = "blocked:invalid_time" }
  end
  local take, err = _midi_take(track_idx, item_idx)
  if not take then return { ok = false, reason = err } end
  local ppq = reaper.MIDI_GetPPQPosFromProjTime(take, at_sec)
  for i = 0, select(3, reaper.MIDI_CountEvts(take)) - 1 do
    local _, _, _, ppos, _, _, cnum = reaper.MIDI_GetCC(take, i)
    if cnum == cc_num and math.abs(ppos - ppq) < 0.5 then
      reaper.MIDI_SetCC(take, i, false, false, ppq, 0xB0, 0, cc_num, val, true)
      reaper.MIDI_Sort(take)
      return {
        ok = true,
        value = { updated = true },
        affected = { { kind = "midi_cc", track = track_idx, item = item_idx } },
      }
    end
  end
  reaper.MIDI_InsertCC(take, false, false, ppq, 0xB0, 0, cc_num, val)
  reaper.MIDI_Sort(take)
  return {
    ok = true,
    value = { updated = false },
    affected = { { kind = "midi_cc", track = track_idx, item = item_idx } },
  }
end

function std_midi.count_events(track_idx, item_idx, log)
  local take, err = _midi_take(track_idx, item_idx)
  if not take then return { ok = false, reason = err } end
  local _, notes, ccs, texts = reaper.MIDI_CountEvts(take)
  return { ok = true, value = { notes = notes, ccs = ccs, text_events = texts } }
end
